/**
 * Claims and evidence in a real browser against the real API and its worker,
 * with a small fake model behind the connection: a check finds the sentence
 * "6 of 10 tests passed" in the article and links it to the source, an edit
 * makes it need rechecking, a recheck finds the new figure contradicted, and
 * the writer keeps the sentence as written.
 */
import type { Server } from 'node:http';

import { expect, test, type Page } from '@playwright/test';

import { startFakeModelEndpoint } from './fakeModelEndpoint';
import { article, saveStatus, signedIn } from './helpers';

const PORT = 8071;
const NOTES = ['## Run on the new index', '', 'Suite: retrieval-v2. 6 of 10 tests passed.', '', 'Reranker was on for this run.', ''].join('\n');
const TEXT = 'We moved the suite last week. 6 of 10 tests passed. I read that as a decent first result.';

let endpoint: Server;

test.beforeAll(async () => {
  endpoint = await startFakeModelEndpoint(PORT, { scripted: true });
});

test.afterAll(async () => {
  await new Promise((resolve) => endpoint.close(resolve));
});

/** The specs after this one expect no project and no model connection, so what this one made is removed again. */
async function cleanUp(page: Page, projectId: string | null) {
  await page.evaluate(async (project) => {
    const token = document.cookie.split('; ').find((cookie) => cookie.startsWith('groundscribe_csrf='))?.split('=')[1] ?? '';
    const headers = { 'X-CSRF-Token': decodeURIComponent(token) };
    if (project) await fetch(`/api/projects/${project}`, { method: 'DELETE', headers });
    await fetch('/api/settings/model-connection', { method: 'DELETE', headers });
  }, projectId);
}

test('a check links a claim to its source, an edit asks for another, and a finding can be kept as written', async ({ page }) => {
  await signedIn(page);
  const panel = page.getByRole('complementary', { name: 'Evidence' });
  const rail = page.getByRole('complementary').first();
  const passed = (state: string) => article(page).locator(`.claim--${state}`, { hasText: /\d of 10 tests passed/ });
  let projectId: string | null = null;

  try {
    await test.step('a model connection is tested and saved in Settings', async () => {
      await page.getByRole('link', { name: 'Settings' }).click();
      await page.getByLabel('Base URL').fill(`http://127.0.0.1:${PORT}/v1`);
      await page.getByLabel(/^API key/).fill('sk-test-1234');
      await page.getByLabel('Model identifier').fill('example-model');
      await page.getByRole('button', { name: 'Test connection' }).click();
      await expect(page.getByText('This connection works.')).toBeVisible({ timeout: 60_000 });
      await page.getByRole('button', { name: 'Save', exact: true }).click();
      await expect(page.getByText('Saved.')).toBeVisible();
    });

    await test.step('a project is started and a source is added from the editor\'s rail', async () => {
      await page.getByRole('link', { name: 'Projects' }).click();
      await page.getByRole('button', { name: 'New project' }).first().click();
      await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
      projectId = /\/projects\/([^/]+)\/articles\/([^/]+)\/editor$/.exec(page.url())?.[1] ?? null;
      await expect(rail.getByText('No factual claims marked yet.')).toBeVisible();
      await expect(rail.getByText('No sources yet. Add a source to check claims.')).toBeVisible();

      await rail.locator('input[type="file"]').setInputFiles({ name: 'eval-run-notes.md', mimeType: 'text/markdown', buffer: Buffer.from(NOTES) });

      await expect(rail.getByRole('link', { name: 'eval-run-notes.md' })).toBeVisible();
      await expect(rail.getByText('No sources yet. Add a source to check claims.')).toHaveCount(0, { timeout: 30_000 });
    });

    await test.step('a paragraph is written and saved without anything stopping the typing', async () => {
      await article(page).click();
      await page.keyboard.type(TEXT);

      await expect(article(page)).toContainText(TEXT);
      await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });
    });

    await test.step('Check now marks the sentence and links it to the line it is in the source', async () => {
      await rail.getByRole('button', { name: 'Check now' }).click();

      await expect(passed('evidence')).toHaveText('6 of 10 tests passed', { timeout: 60_000 });
      await expect(rail.getByRole('button', { name: /^Evidence-linked/ })).toContainText('1');
      await expect(rail.getByText(/Checked at revision \d+\./)).toBeVisible();
    });

    await test.step('clicking the sentence shows where the evidence is, with the quote', async () => {
      await passed('evidence').click();

      await expect(panel).toBeVisible();
      await expect(panel.getByText('Evidence-linked', { exact: true })).toBeVisible();
      await expect(panel.getByText(/eval-run-notes\.md · revision 1 · line \d/)).toBeVisible();
      await expect(panel.locator('mark')).toHaveText('6 of 10 tests passed');
      await expect(panel.getByRole('link', { name: /Open the original at line/ })).toBeVisible();
    });

    await test.step('changing 6 to 9 makes the claim need rechecking', async () => {
      await passed('evidence').dblclick({ position: { x: 3, y: 8 } });
      await page.keyboard.type('9');

      await expect(article(page)).toContainText('9 of 10 tests passed');
      await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });
      await expect(panel.getByText('Needs rechecking', { exact: true })).toBeVisible({ timeout: 15_000 });
      await expect(passed('recheck')).toHaveText('9 of 10 tests passed');
    });

    await test.step('Recheck finds the new figure contradicted by the source', async () => {
      await panel.getByRole('button', { name: 'Recheck' }).click();

      await expect(panel.getByText('Contradicted', { exact: true })).toBeVisible({ timeout: 60_000 });
      await expect(passed('contradicted')).toHaveText('9 of 10 tests passed');
      await expect(panel.getByText('Contradicts', { exact: true })).toBeVisible();
    });

    await test.step('the sentence is kept as written, with a reason', async () => {
      await panel.getByRole('button', { name: 'Keep as written and resolve' }).click();
      const dialog = page.getByRole('dialog', { name: 'Keep as written and resolve' });
      await expect(dialog.getByRole('button', { name: 'Resolve finding' })).toHaveAttribute('aria-disabled', 'true');
      await dialog.getByRole('radio', { name: 'The source is wrong or out of date' }).check();
      await dialog.getByRole('button', { name: 'Resolve finding' }).click();

      await expect(dialog).toHaveCount(0);
      await expect(panel.getByText('Resolved', { exact: true })).toBeVisible();
      await expect(panel.getByText('You decided to keep this as written.')).toBeVisible();
      await expect(passed('resolved')).toHaveText('9 of 10 tests passed');
    });

    await test.step('after a reload the claim is still resolved', async () => {
      await page.reload();

      await expect(passed('resolved')).toHaveText('9 of 10 tests passed');
      await expect(rail.getByRole('button', { name: /^Resolved/ })).toContainText('1');
      await passed('resolved').click();
      await expect(panel.getByText('Resolved', { exact: true })).toBeVisible();
    });
  } finally {
    await cleanUp(page, projectId);
  }
});
