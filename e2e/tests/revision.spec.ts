/**
 * Notes on the whole article, in a real browser against the real API and its worker, with a small fake model behind
 * the connection: a writer writes three paragraphs, has one sentence linked to a source by a check, leaves a note on
 * the whole article and asks for a revision. The model writes the article again with the last paragraph shorter. The
 * writer reviews it, sees which paragraph changes, uses it in one step, and finds the changed paragraph new, the
 * linked sentence still marked, the replaced text kept as the version "Before revision" and Undo one click away.
 */
import type { Server } from 'node:http';

import { expect, test, type Page } from '@playwright/test';

import { REVISION_NOTE, startFakeModelEndpoint } from './fakeModelEndpoint';
import { article, saveStatus, signedIn } from './helpers';

const PORT = 8074;
const NOTES = ['## Run on the new index', '', 'Suite: retrieval-v2. 6 of 10 tests passed.', '', 'Reranker was on for this run.', ''].join('\n');
const FIRST = 'We moved the suite last week and compared the pass rates between the two indexes.';
const SECOND = 'The old index was quick. 6 of 10 tests passed. I read that as a decent first result.';
const LAST = 'I kept going without checking much, and the closing weeks were spent tuning the chunk overlap and rewriting the questions we had got wrong.';
/** What the scripted model keeps of the last paragraph. */
const SHORTENED = 'I kept going without checking much.';

test.setTimeout(150_000);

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

test('a note on the whole article is answered by a revision that is reviewed, used in one step and can be undone', async ({ page }) => {
  await signedIn(page);
  const rail = page.getByRole('complementary').first();
  const comments = page.getByRole('region', { name: 'Comments', exact: true });
  const whole = page.getByRole('region', { name: 'Whole article' });
  const review = page.getByRole('dialog', { name: 'Review the revision' });
  const linked = article(page).locator('.claim--evidence', { hasText: '6 of 10 tests passed' });
  let projectId: string | null = null;
  let articleId: string | null = null;

  try {
    await test.step('a model connection is saved, and a project is started with a source', async () => {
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
      [, projectId = null, articleId = null] = /\/projects\/([^/]+)\/articles\/([^/]+)\/editor$/.exec(page.url()) ?? [];
      await rail.locator('input[type="file"]').setInputFiles({ name: 'eval-run-notes.md', mimeType: 'text/markdown', buffer: Buffer.from(NOTES) });
      await expect(rail.getByRole('link', { name: 'eval-run-notes.md' })).toBeVisible();
      await expect(rail.getByText('No sources yet. Add a source to check claims.')).toHaveCount(0, { timeout: 30_000 });
    });

    await test.step('three paragraphs are written, and a check links one sentence to the source', async () => {
      await article(page).click();
      await page.keyboard.type(FIRST);
      await page.keyboard.press('Enter');
      await page.keyboard.type(SECOND);
      await page.keyboard.press('Enter');
      await page.keyboard.type(LAST);
      await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });

      await rail.getByRole('button', { name: 'Check now' }).click();
      await expect(linked).toHaveText('6 of 10 tests passed', { timeout: 60_000 });
    });

    await test.step('a note on the whole article is added in the Comments tab', async () => {
      await page.getByRole('tab', { name: /^Comments/ }).click();
      await expect(whole.getByRole('button', { name: 'Revise the article' })).toHaveCount(0);

      await whole.getByRole('button', { name: 'Add a note on the whole article' }).click();
      await expect(whole.getByRole('textbox', { name: 'Note on the whole article' })).toBeFocused();
      await page.keyboard.type('Make the closing paragraph much shorter.');
      await page.keyboard.press('Control+Enter');

      const note = whole.getByRole('listitem').filter({ hasText: 'Make the closing paragraph much shorter.' });
      await expect(note).toContainText('Pending');
      await expect(page.getByRole('tab', { name: /^Comments/ })).toHaveText('Comments · 1');
      await expect(whole.getByRole('button', { name: 'Revise the article (1 note)' })).toBeEnabled();
    });

    await test.step('the revision is asked for, shows that it is being written, and is ready without the article changing', async () => {
      await whole.getByRole('button', { name: 'Revise the article (1 note)' }).click();
      await expect(whole.getByText('Revising the article…')).toBeVisible();
      await expect(whole.getByRole('button', { name: 'Stop' })).toBeVisible();
      await expect(whole.getByRole('button', { name: 'Revise the article (1 note)' })).toHaveAttribute('aria-disabled', 'true');

      await expect(page.getByText('A revision of the article is ready.', { exact: true })).toBeVisible({ timeout: 60_000 });
      await expect(whole.getByText('Revision ready')).toBeVisible();
      await expect(article(page)).toContainText(LAST);
    });

    await test.step('the review shows which paragraph changes, what the model says, and keeps the rest folded away or plain', async () => {
      await page.getByRole('button', { name: 'Review the revision' }).first().click();

      await expect(review).toBeVisible();
      await expect(review.getByText('Make the closing paragraph much shorter.')).toBeVisible();
      await expect(review.locator('code')).toHaveText('[TODO: the number]');
      await expect(review).toContainText(REVISION_NOTE.replace(/`/g, ''));
      await expect(review.getByText(/^1 paragraph rewritten, 2 unchanged\.$/)).toBeVisible();
      await expect(review.locator('del')).toContainText('and the closing weeks were spent');
      await expect(review.locator('ins')).toContainText(SHORTENED);
      await expect(review.getByText(FIRST)).toBeVisible();
      await expect(review.getByRole('button', { name: 'Use the revision' })).toBeVisible();
      await expect(review.getByRole('button', { name: 'Discard' })).toBeVisible();
      await expect(review.getByRole('button', { name: 'Close' })).toBeVisible();
    });

    await test.step('Close leaves it waiting, and using it replaces the paragraph and keeps the linked sentence marked', async () => {
      await review.getByRole('button', { name: 'Close' }).click();
      await expect(review).toHaveCount(0);
      await expect(page.getByText('A revision of the article is ready.', { exact: true })).toBeVisible();

      await page.getByRole('button', { name: 'Review the revision' }).first().click();
      await review.getByRole('button', { name: 'Use the revision' }).click();

      await expect(review).toHaveCount(0);
      await expect(article(page)).toContainText(SHORTENED);
      await expect(article(page)).not.toContainText('and the closing weeks were spent');
      await expect(article(page)).toContainText(FIRST);
      await expect(linked).toHaveText('6 of 10 tests passed');
      await expect(page.getByText('The article was revised.')).toBeVisible();
      await expect(page.getByText('The earlier text is kept as the version "Before revision".')).toBeVisible();
      await expect(whole.getByText('Applied')).toBeVisible();
      await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });
    });

    await test.step('Undo brings the old paragraph back in one step', async () => {
      await page.locator('.banner', { hasText: 'The article was revised.' }).getByRole('button', { name: 'Undo' }).click();

      await expect(article(page)).toContainText(LAST);
      await expect(linked).toHaveText('6 of 10 tests passed');
      await expect(page.getByText('The article was revised.')).toHaveCount(0);
      await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });
    });

    await test.step('the replaced text is kept in Versions under the name "Before revision"', async () => {
      await page.goto(`/projects/${projectId}/articles/${articleId}/versions`);

      await expect(page.getByRole('heading', { name: 'Versions', level: 1 })).toBeVisible();
      await expect(page.getByText('Before revision')).toBeVisible();
    });
  } finally {
    await cleanUp(page, projectId);
  }
});
