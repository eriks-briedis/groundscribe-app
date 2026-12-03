/**
 * The model calls, in a real browser against the real API and its worker, with a small fake model behind the connection:
 * the writer saves a connection, writes an article and has it reviewed. Then every model call can be read. The link
 * beside the verdict opens the project's list kept to that one run, the operation shows its call, and the call shows the
 * words the model was sent and the words it answered. Under Settings the same review is listed with the connection test
 * that came before it. The traces are deleted, from the project and then for the whole account, and the article stays.
 */
import type { Server } from 'node:http';

import { expect, test, type Page } from '@playwright/test';

import { REVIEW_SUMMARY, startFakeModelEndpoint } from './fakeModelEndpoint';
import { article, saveStatus, signedIn } from './helpers';

const PORT = 8077;
const HEADING = 'Run on the new index';
const PARAGRAPHS = [
  'We moved the retrieval suite to the new index last week. Then we compared the pass rates.',
  'The old index was quick. 6 of 10 tests passed. I read that as a decent first result.',
  'I kept going without checking much. The closing weeks went on tuning.',
];

test.setTimeout(150_000);
test.use({ permissions: ['clipboard-read', 'clipboard-write'] });

let endpoint: Server;

test.beforeAll(async () => {
  endpoint = await startFakeModelEndpoint(PORT, { scripted: true });
});

test.afterAll(async () => {
  await new Promise((resolve) => endpoint.close(resolve));
});

/** The specs after this one expect no project, no model connection and no traces, so what this one made is removed again. */
async function cleanUp(page: Page, projectId: string | null) {
  await page.evaluate(async (project) => {
    const token = document.cookie.split('; ').find((cookie) => cookie.startsWith('groundscribe_csrf='))?.split('=')[1] ?? '';
    const headers = { 'X-CSRF-Token': decodeURIComponent(token) };
    if (project) await fetch(`/api/projects/${project}`, { method: 'DELETE', headers });
    await fetch('/api/settings/model-connection', { method: 'DELETE', headers });
    await fetch('/api/settings/traces', { method: 'DELETE', headers });
  }, projectId);
}

test('a review can be traced to the words the model was sent and the words it answered, and the traces can be deleted', async ({ page }) => {
  await signedIn(page);
  const notes = page.getByRole('region', { name: 'Notes from the editor' });
  const rows = page.getByRole('table', { name: 'Model calls' }).getByRole('row');
  let projectId: string | null = null;

  try {
    await test.step('a connection is saved, and an article is written and reviewed', async () => {
      await page.getByRole('link', { name: 'Settings' }).click();
      await page.getByLabel('Base URL').fill(`http://127.0.0.1:${PORT}/v1`);
      await page.getByLabel(/^API key/).fill('sk-test-1234');
      await page.getByLabel('Model identifier').fill('example-model');
      await page.getByRole('button', { name: 'Test connection' }).click();
      await expect(page.getByText('This connection works.')).toBeVisible({ timeout: 60_000 });
      await page.getByRole('button', { name: 'Save', exact: true }).click();
      await expect(page.getByText('Saved.')).toBeVisible();

      await page.getByRole('link', { name: 'Projects' }).click();
      await page.getByRole('button', { name: 'New project' }).first().click();
      await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
      projectId = /\/projects\/([^/]+)\/articles\/([^/]+)\/editor$/.exec(page.url())?.[1] ?? null;

      await article(page).click();
      await page.keyboard.type(`## ${HEADING}`);
      await page.keyboard.press('Enter');
      for (const paragraph of PARAGRAPHS) {
        await page.keyboard.type(paragraph);
        await page.keyboard.press('Enter');
      }
      await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });

      await page.getByRole('button', { name: 'Review article' }).click();
      await page.getByRole('dialog', { name: 'Review the article' }).getByRole('button', { name: 'Start review' }).click();
      await expect(notes.getByText('Nearly ready: a few things to settle first.')).toBeVisible({ timeout: 60_000 });
    });

    await test.step('the link beside the verdict opens the model calls of that one run', async () => {
      await notes.getByRole('link', { name: 'Show model calls' }).click();

      await expect(page).toHaveURL(/\/projects\/[^/]+\/model-calls\?job=[^&]+&article=[^&]+$/);
      await expect(page.getByRole('heading', { name: 'Model calls', level: 1 })).toBeVisible();
      await expect(page.getByText('Showing the model calls of one run.')).toBeVisible();
      await expect(rows).toHaveCount(2);
      const review = rows.filter({ hasText: 'Review' });
      await expect(review).toContainText('1 call');
      await expect(review).toContainText('Done');
    });

    await test.step('show all lists the run among the project\'s model calls, and the browser goes back to the one run', async () => {
      await page.getByRole('link', { name: 'Show all' }).click();
      await expect(page).toHaveURL(/\/projects\/[^/]+\/model-calls\?article=[^&]+$/);
      await expect(page.getByText('Showing the model calls of one run.')).toHaveCount(0);
      await expect(rows.filter({ hasText: 'Review' })).toHaveCount(1);

      await page.goBack();
      await expect(page.getByText('Showing the model calls of one run.')).toBeVisible();
      await page.goForward();
    });

    await test.step('the operation shows its call, and the call shows what was sent and what came back', async () => {
      await rows.filter({ hasText: 'Review' }).getByRole('link', { name: 'Review' }).click();
      await expect(page.getByRole('heading', { name: 'Review', level: 1 })).toBeVisible();
      await page.getByRole('link', { name: 'Call 1' }).click();

      await expect(page).toHaveURL(/\/model-calls\/[^/]+\/calls\/[^/?]+\?article=[^&]+$/);
      await expect(page.getByRole('heading', { name: 'Call 1', level: 1 })).toBeVisible();
      const messages = page.getByRole('list', { name: 'Messages sent' });
      await expect(messages).toContainText(HEADING);
      await expect(messages).toContainText('The old index was quick. 6 of 10 tests passed.');
      await expect(page.getByRole('heading', { name: 'What the model answered', level: 3 })).toBeVisible();
      await expect(page.getByRole('region', { name: 'Response' })).toContainText(REVIEW_SUMMARY);
      await expect(page.getByRole('main')).toContainText('example-model');

      const boxes = page.getByRole('region', { name: 'Request' }).locator('.payload__text');
      await expect(boxes.last()).toHaveClass(/scroll-box/);
      expect(await boxes.last().evaluate((box) => box.scrollHeight > box.clientHeight)).toBe(true);
    });

    await test.step('the request can be seen as the JSON it was stored as, and copied', async () => {
      const request = page.getByRole('region', { name: 'Request' });
      await request.getByRole('button', { name: 'Raw JSON' }).click();
      await expect(request).toContainText('"rendered_prompt"');
      await expect(request.getByRole('list', { name: 'Messages sent' })).toHaveCount(0);
      await request.getByRole('button', { name: 'Copy messages' }).click();
      await expect(request.getByText('Copied.')).toBeVisible();
      expect(await page.evaluate(() => navigator.clipboard.readText())).toContain('"messages"');

      await page.goBack();
      await expect(page.getByRole('heading', { name: 'Review', level: 1 })).toBeVisible();
    });

    await test.step('the way back to the editor is still there two clicks in', async () => {
      await expect(page).toHaveURL(/\/model-calls\/[^/?]+\?article=[^&]+$/);
      await page.getByRole('link', { name: 'Back to editor' }).click();

      await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
      await expect(article(page)).toContainText(HEADING);
    });

    await test.step('under Settings the review is listed with the connection test that came before it', async () => {
      await page.goto('/settings/model');
      await page.getByRole('navigation', { name: 'Settings' }).getByRole('link', { name: 'Model calls' }).click();

      await expect(page).toHaveURL(/\/settings\/model-calls$/);
      await expect(page.getByRole('heading', { name: 'Model calls', level: 1 })).toBeVisible();
      await expect(rows.filter({ hasText: 'Connection test' }).first()).toContainText('No project');
      await expect(rows.filter({ hasText: 'Review' }).first()).toBeVisible();
      await rows.filter({ hasText: 'Connection test' }).first().getByRole('link', { name: 'Connection test' }).click();
      await expect(page.getByRole('heading', { name: 'Connection test', level: 1 })).toBeVisible();
      await expect(page.getByRole('link', { name: /^Call \d+$/ }).first()).toBeVisible();
    });

    await test.step('the traces of the project are deleted, and the article stays', async () => {
      await page.goto(`/projects/${projectId}/model-calls`);
      await page.getByRole('button', { name: 'Delete traces' }).click();
      const dialog = page.getByRole('dialog', { name: 'Delete the traces of this project?' });
      await expect(dialog).toContainText('Your articles, sources, claims and comments are not touched.');
      await dialog.getByRole('button', { name: 'Delete traces' }).click();

      await expect(page.getByText('The traces were deleted.')).toBeVisible();
      await expect(page.getByRole('heading', { name: 'No model calls yet' })).toBeVisible();
      await page.getByRole('link', { name: 'Back to the project' }).click();
      await page.getByRole('list', { name: 'Articles' }).getByRole('link', { name: HEADING, exact: true }).click();
      await expect(article(page)).toContainText(HEADING);
    });

    await test.step('all of the account\'s traces are deleted from Settings', async () => {
      await page.goto('/settings/model-calls');
      await page.getByRole('button', { name: 'Delete all traces' }).click();
      await page.getByRole('dialog', { name: 'Delete all your traces?' }).getByRole('button', { name: 'Delete traces' }).click();

      await expect(page.getByRole('heading', { name: 'No model calls yet' })).toBeVisible();
    });
  } finally {
    await cleanUp(page, projectId);
  }
});
