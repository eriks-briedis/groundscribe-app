/**
 * A draft from pointers in a real browser against the real API and its worker,
 * with a small fake model behind the connection that streams a short article:
 * the pointers are written on the brief screen, the draft arrives in the
 * empty editor with its title, one Undo brings back the empty page, and a
 * second draft is added below text the writer wrote.
 */
import type { Server } from 'node:http';

import { expect, test, type Page } from '@playwright/test';

import { DRAFT_TITLE, startFakeModelEndpoint } from './fakeModelEndpoint';
import { article, saveStatus, signedIn } from './helpers';

const PORT = 8072;
const POINTERS = 'The pass rate hid the failure that mattered. Every multi-hop question failed.';
const OWN_TEXT = 'My own sentence, written before the second draft.';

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

const titles = (page: Page) => article(page).getByRole('heading', { name: DRAFT_TITLE });

/** From the editor to the brief screen and back to the editor with a draft on its way. */
async function generateDraft(page: Page, articlePath: string) {
  await page.getByRole('link', { name: 'Draft', exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`${articlePath}/draft$`));
  await page.getByRole('button', { name: 'Generate draft' }).click();
  await expect(page).toHaveURL(new RegExp(`${articlePath}/editor$`));
}

test('pointers become a draft in the editor, which Undo takes back, and a second draft is added below the writer\'s text', async ({ page }) => {
  await signedIn(page);
  let projectId: string | null = null;
  let articleId: string | null = null;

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

    await test.step('a new project opens its empty editor, which offers a draft from pointers', async () => {
      await page.getByRole('link', { name: 'Projects' }).click();
      await page.getByRole('button', { name: 'New project' }).first().click();
      await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
      [, projectId = null, articleId = null] = /\/projects\/([^/]+)\/articles\/([^/]+)\/editor$/.exec(page.url()) ?? [];

      await expect(page.getByText('Or have one written: draft from pointers.')).toBeVisible();
    });

    await test.step('the brief is written without any source, and Generate draft leads back to the editor', async () => {
      await page.getByRole('link', { name: 'draft from pointers' }).click();
      await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/draft$/);
      await expect(page.getByText('No sources yet. The draft is written from your pointers alone, with a visible TODO wherever a fact is needed.')).toBeVisible();
      await expect(page.getByRole('textbox', { name: 'What should the article say?' })).toBeFocused();

      await page.getByRole('textbox', { name: 'What should the article say?' }).fill(POINTERS);
      await page.getByRole('button', { name: 'Generate draft' }).click();

      await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
    });

    await test.step('the draft is followed while it is written, and arrives with its title', async () => {
      await expect(page.getByText('Writing the draft…')).toBeVisible();
      await expect(page.getByRole('button', { name: 'Stop' })).toBeVisible();

      await expect(titles(page)).toBeVisible({ timeout: 60_000 });
      await expect(article(page)).toContainText('Every multi-hop question failed.');
      await expect(article(page)).toContainText('[TODO: add the number of multi-hop questions]');
      await expect(page.getByText('Draft inserted.')).toBeVisible();
      await expect(page.getByRole('button', { name: DRAFT_TITLE })).toBeVisible();
      await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });
    });

    await test.step('Undo brings back the empty page, and Redo the draft', async () => {
      await page.getByRole('button', { name: 'Undo' }).click();

      await expect(titles(page)).toHaveCount(0);
      await expect(page.getByText('Or have one written: draft from pointers.')).toBeVisible();

      await page.getByRole('button', { name: 'Redo' }).click();

      await expect(titles(page)).toBeVisible();
      await expect(page.getByText('Or have one written: draft from pointers.')).toHaveCount(0);
    });

    await test.step('a second draft, asked for beside the writer\'s own text, is offered and added below it', async () => {
      await article(page).click();
      await page.keyboard.press('Control+End');
      await page.keyboard.press('Enter');
      await page.keyboard.type(OWN_TEXT);
      await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });

      await generateDraft(page, `/projects/${projectId}/articles/${articleId}`);

      await expect(page.getByText(/The draft is ready \(\d+ words\)\./)).toBeVisible({ timeout: 60_000 });
      await expect(page.getByRole('button', { name: 'Replace the article' })).toBeVisible();
      await expect(titles(page)).toHaveCount(1);

      await page.getByRole('button', { name: 'Add it below' }).click();

      await expect(titles(page)).toHaveCount(2);
      await expect(article(page)).toContainText(OWN_TEXT);
    });

    await test.step('after a reload the draft is not offered again', async () => {
      await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });
      await page.reload();

      await expect(titles(page)).toHaveCount(2);
      await expect(page.getByText(/The draft is ready/)).toHaveCount(0);
    });
  } finally {
    await cleanUp(page, projectId);
  }
});
