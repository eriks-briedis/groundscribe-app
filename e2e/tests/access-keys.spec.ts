/**
 * Access keys: a writer makes one in Settings, a program uses it on `/mcp` to add sources to a project as a raw
 * JSON-RPC client would, the writer reads where the sources came from, and revoking the key shuts the program out.
 * Against the real API and its worker.
 */
import { expect, test, type APIRequestContext, type Page } from '@playwright/test';

import { signedIn } from './helpers';

test.use({ permissions: ['clipboard-read', 'clipboard-write'] });

const KEY_NAME = 'Assistant';
const TITLE = 'Notes from an assistant';

const NOTES = ['## Run on the new index', '', 'Suite: retrieval-v2. 6 of 10 tests passed.', '', 'Reranker was on for this run.', ''].join('\n');
const RESULTS = ['suite,passed,total', 'retrieval-v2,6,10', ''].join('\n');

/** What a client sends with every call: the key, and both ways of answering named, as the protocol asks. */
const headers = (key: string) => ({
  Authorization: `Bearer ${key}`,
  Accept: 'application/json, text/event-stream',
  'Content-Type': 'application/json',
});

/** A client that speaks to the endpoint in plain JSON-RPC over HTTP; the server keeps nothing between calls. */
function program(request: APIRequestContext, endpoint: string, key: string) {
  let id = 0;
  const rpc = (method: string, params: Record<string, unknown>) =>
    request.post(endpoint, { headers: headers(key), data: { jsonrpc: '2.0', id: ++id, method, params } });

  const call = async (tool: string, args: Record<string, unknown>) => {
    const response = await rpc('tools/call', { name: tool, arguments: args });
    expect(response.status(), await response.text()).toBe(200);
    const { result } = await response.json();
    expect(result.isError, JSON.stringify(result.content)).toBe(false);
    return result.structuredContent;
  };

  return { rpc, call };
}

/** The specs after this one expect no project, so what this one made is removed again, and no key is left. */
async function cleanUp(page: Page, projectId: string | null) {
  await page.evaluate(async (project) => {
    const token = document.cookie.split('; ').find((cookie) => cookie.startsWith('groundscribe_csrf='))?.split('=')[1] ?? '';
    const headers = { 'X-CSRF-Token': decodeURIComponent(token) };
    if (project) await fetch(`/api/projects/${project}`, { method: 'DELETE', headers });
    const { keys } = await (await fetch('/api/settings/access-keys')).json();
    for (const key of keys as { id: string }[]) await fetch(`/api/settings/access-keys/${key.id}`, { method: 'DELETE', headers });
  }, projectId);
}

test('a writer makes an access key, a program adds sources with it, and revoking the key shuts the program out', async ({ page, request }) => {
  let projectId: string | null = null;
  try {
    await signedIn(page);

    let key = '';
    let endpoint = '';
    await test.step('the key is made in Settings and shown once, with the address of this server', async () => {
      await page.getByRole('link', { name: 'Settings' }).click();
      await page.getByRole('navigation', { name: 'Settings' }).getByRole('link', { name: 'Access keys' }).click();
      await expect(page).toHaveURL(/\/settings\/access-keys$/);
      await expect(page.getByText('You have no access keys.')).toBeVisible();

      await page.getByLabel('Name', { exact: true }).fill(KEY_NAME);
      await page.getByRole('button', { name: 'Make key' }).click();

      const panel = page.getByRole('region', { name: `New access key: ${KEY_NAME}` });
      await expect(panel).toBeFocused();
      await expect(panel).toContainText('This key will not be shown again.');
      key = (await panel.locator('pre').nth(0).innerText()).trim();
      endpoint = (await panel.locator('pre').nth(1).innerText()).trim();
      expect(key).toMatch(/^gsk_\S{20,}$/);
      expect(endpoint).toBe('http://127.0.0.1:5185/mcp');
      await expect(panel.locator('pre').nth(2)).toContainText(`Bearer ${key}`);

      await panel.getByRole('button', { name: 'Copy key' }).click();
      await expect(panel.getByText('Key copied.')).toBeVisible();
      expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(key);

      const entry = page.getByRole('list', { name: 'Access keys' }).getByRole('listitem');
      await expect(entry).toContainText(KEY_NAME);
      await expect(entry).toContainText(`${key.slice(0, 8)}…`);
      await expect(entry).toContainText('Never used');
      expect(await entry.innerText()).not.toContain(key);
    });

    await test.step('the program starts a project and previews two sources with their origins', async () => {
      const client = program(request, endpoint, key);

      const started = await client.rpc('initialize', {
        protocolVersion: '2025-06-18',
        capabilities: {},
        clientInfo: { name: 'e2e-client', version: '1' },
      });
      expect(started.status(), await started.text()).toBe(200);
      expect((await started.json()).result.serverInfo.name).toBe('groundscribe');

      projectId = (await client.call('create_project', { title: TITLE })).id;
      const preview = await client.call('preview_source_import', {
        project_id: projectId,
        sources: [
          {
            title: 'Eval notes',
            content: NOTES,
            file_name: 'eval-notes.md',
            origin: 'docs/eval-notes.md',
            origin_revision: '9f2c1ab',
            origin_author: 'Writer',
            origin_recorded_at: '2026-03-04T12:00:00Z',
          },
          { title: 'Retrieval results', content: RESULTS, file_name: 'results.csv', origin: 'results/2026-03/retrieval.csv' },
        ],
      });
      expect(preview.counts).toMatchObject({ add: 2, update: 0, unchanged: 0, rejected: 0 });

      const committed = await client.call('commit_source_import', { import_id: preview.import_id });
      expect(committed.counts).toMatchObject({ added: 2, failed: 0 });
      expect(committed.url_path).toBe(`/projects/${projectId}/sources`);
    });

    await test.step('the writer finds both sources once they are read, and sees where each came from', async () => {
      await page.goto(`/projects/${projectId}/sources`);
      const list = page.getByRole('list', { name: 'Sources' });
      const row = (name: string) => list.getByRole('listitem').filter({ has: page.getByRole('button', { name, exact: true }) });
      const viewer = page.getByLabel('Text of the selected source');
      await expect(row('Eval notes')).toContainText('Ready, addressable by line', { timeout: 20_000 });
      await expect(row('Retrieval results')).toContainText('Ready, addressable by row', { timeout: 20_000 });

      await page.getByRole('button', { name: 'Read Eval notes' }).click();
      await expect(viewer.getByText(/6 of 10 tests passed/)).toBeVisible();
      const origin = viewer.locator('dl');
      await expect(origin).toContainText('From');
      await expect(origin).toContainText('docs/eval-notes.md');
      await expect(origin).toContainText('9f2c1ab');
      await expect(origin).toContainText('Writer');
      await expect(origin.locator('time')).toHaveAttribute('datetime', /^2026-03-04T12:00:00/);

      await page.getByRole('button', { name: 'Read Retrieval results' }).click();
      await expect(viewer.getByText('retrieval-v2,6,10')).toBeVisible();
      await expect(origin).toContainText('results/2026-03/retrieval.csv');
      await expect(origin).not.toContainText('Author');
    });

    await test.step('the list says the key was used, and the key does not open the web API', async () => {
      await page.goto('/settings/access-keys');
      await expect(page.getByRole('list', { name: 'Access keys' }).getByRole('listitem')).toContainText('Last used');

      const web = await request.get('/api/projects', { headers: { Authorization: `Bearer ${key}` } });
      expect(web.status()).toBe(401);
    });

    await test.step('revoking the key, after being told what it means, shuts the program out', async () => {
      await page.getByRole('button', { name: `Revoke ${KEY_NAME}` }).click();
      const dialog = page.getByRole('dialog', { name: `Revoke ${KEY_NAME}?` });
      await expect(dialog).toContainText('refused from its very next call');
      await dialog.getByRole('button', { name: 'Revoke key' }).click();

      await expect(page.getByRole('status').filter({ hasText: `Revoked ${KEY_NAME}.` })).toBeVisible();
      await expect(page.getByText('You have no access keys.')).toBeVisible();

      const refused = await program(request, endpoint, key).rpc('tools/call', { name: 'list_projects', arguments: {} });
      expect(refused.status()).toBe(401);
      expect(refused.headers()['www-authenticate']).toContain('Bearer');
    });
  } finally {
    await cleanUp(page, projectId);
  }
});
