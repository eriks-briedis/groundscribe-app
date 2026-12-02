/**
 * Comments and proposed edits in a real browser against the real API and its
 * worker, with a small fake model behind the connection that answers an
 * instruction with a rewritten sentence: the writer comments on a sentence,
 * asks for a fix, sees the proposal drawn in the article without the article
 * changing, accepts it, keeps it over a reload and takes it back with Undo;
 * a second comment's proposal is rejected and the text stays as written; and
 * when the server refuses an accept, what the writer typed meanwhile and the
 * accepted text both stay, and the decision waits for another try.
 */
import type { Server } from 'node:http';

import { expect, test, type Page } from '@playwright/test';

import { LEAD_SENTENCE, startFakeModelEndpoint } from './fakeModelEndpoint';
import { article, saveStatus, signedIn } from './helpers';

const PORT = 8073;
const FIRST = 'We moved the retrieval suite to the new index last week.';
const SECOND = 'I kept going without checking much.';
const PARAGRAPHS = [`${FIRST} Then we compared the pass rates.`, `The old index was quick. ${SECOND}`];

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

/** Selects `wanted` the way a mouse drag would leave it, inside the focused article. */
async function select(page: Page, wanted: string) {
  await article(page).focus();
  await article(page).evaluate((root, words) => {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const at = node.textContent?.indexOf(words) ?? -1;
      if (at < 0) continue;
      const range = document.createRange();
      range.setStart(node, at);
      range.setEnd(node, at + words.length);
      window.getSelection()?.removeAllRanges();
      window.getSelection()?.addRange(range);
      return;
    }
    throw new Error(`"${words}" is not in the article`);
  }, wanted);
}

test('a comment is fixed by the model, shown in the article, accepted, kept over a reload and taken back; another is rejected', async ({ page }) => {
  await signedIn(page);
  const panel = page.getByRole('region', { name: 'Comments' });
  const card = (instruction: string) => panel.getByRole('listitem').filter({ hasText: instruction });
  const waiting = page.getByRole('tab', { name: /^Comments/ });
  let projectId: string | null = null;

  /** Selects the words, writes the instruction in the box at the selection and adds the comment. */
  async function comment(on: string, instruction: string) {
    const box = page.getByRole('form', { name: 'New comment' });
    await select(page, on);
    // The toolbar's button: a second one floats beside the selection while the article has the focus.
    await page.getByRole('toolbar', { name: 'Formatting' }).getByRole('button', { name: 'Comment on selection' }).click();
    await expect(box.getByRole('textbox', { name: 'New comment on the selection' })).toBeFocused();
    await expect(box.locator('blockquote')).toHaveText(on);
    await page.keyboard.type(instruction);
    await box.getByRole('button', { name: 'Add comment' }).click();
    await expect(card(instruction)).toBeVisible();
  }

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

    await test.step('two paragraphs are written in a new project', async () => {
      await page.getByRole('link', { name: 'Projects' }).click();
      await page.getByRole('button', { name: 'New project' }).first().click();
      await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
      projectId = /\/projects\/([^/]+)\/articles\/([^/]+)\/editor$/.exec(page.url())?.[1] ?? null;

      await article(page).click();
      await page.keyboard.type(PARAGRAPHS[0] ?? '');
      await page.keyboard.press('Enter');
      await page.keyboard.type(PARAGRAPHS[1] ?? '');

      await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });
      await expect(waiting).toHaveText('Comments · 0');
      // The comments are listed in the panel too, which is where the cards are looked for below.
      await waiting.click();
    });

    await test.step('a comment on a sentence is added from the selection', async () => {
      await comment(FIRST, 'Lead with what went wrong.');

      await expect(waiting).toHaveText('Comments · 1');
      await expect(card('Lead with what went wrong.')).toContainText('Pending');
      await expect(card('Lead with what went wrong.')).toContainText('On: We moved the retrieval suite to the new index…');
      await expect(article(page).locator('.comment-mark')).toHaveText(FIRST);
      await expect(article(page).locator('.comment-badge')).toHaveText('1');
    });

    await test.step('Fix this brings the proposal into the article without changing the article', async () => {
      await card('Lead with what went wrong.').getByRole('button', { name: 'Fix this' }).click();

      await expect(card('Lead with what went wrong.')).toContainText('Proposed', { timeout: 60_000 });
      await expect(article(page).locator('.proposal-removed')).toHaveText(FIRST);
      await expect(article(page).locator('ins.proposal__added')).toHaveText(LEAD_SENTENCE);
      await expect(saveStatus(page)).toContainText('1 proposal not yet applied');
      await expect(card('Lead with what went wrong.')).toContainText('Rewrote the passage as asked.');
    });

    await test.step('Accept puts it in the article, which is saved', async () => {
      await card('Lead with what went wrong.').getByRole('button', { name: 'Accept' }).click();

      await expect(article(page)).toContainText(LEAD_SENTENCE);
      await expect(article(page)).toContainText('Then we compared the pass rates.');
      await expect(article(page).locator('.proposal-removed')).toHaveCount(0);
      await expect(card('Lead with what went wrong.')).toContainText('Applied');
      await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });
    });

    await test.step('after a reload the new sentence is still there and the comment is applied', async () => {
      await page.reload();

      await expect(article(page)).toContainText(LEAD_SENTENCE);
      await expect(article(page)).not.toContainText(FIRST);
      await waiting.click();
      await expect(card('Lead with what went wrong.')).toContainText('Applied');
    });

    await test.step('Undo brings the old sentence back, and the proposal is on offer again', async () => {
      await card('Lead with what went wrong.').getByRole('button', { name: 'Undo' }).click();

      await expect(article(page)).toContainText(FIRST);
      await expect(article(page).locator('.proposal-removed')).toHaveText(FIRST);
      await expect(card('Lead with what went wrong.')).toContainText('Proposed');
      await expect(article(page).locator('ins.proposal__added')).toHaveText(LEAD_SENTENCE);
    });

    await test.step('a second comment is fixed and its proposal rejected, which leaves the sentence as written', async () => {
      await comment(SECOND, 'Make it shorter.');
      await card('Make it shorter.').getByRole('button', { name: 'Fix this' }).click();
      await expect(card('Make it shorter.')).toContainText('Proposed', { timeout: 60_000 });
      await expect(article(page).locator('.proposal-removed', { hasText: SECOND })).toBeVisible();

      await card('Make it shorter.').getByRole('button', { name: 'Reject' }).click();

      await expect(card('Make it shorter.')).toContainText('Pending');
      await expect(card('Make it shorter.').getByRole('button', { name: 'Fix this' })).toBeVisible();
      await expect(article(page).locator('.proposal-removed', { hasText: SECOND })).toHaveCount(0);
      await expect(article(page)).toContainText(SECOND);
      await expect(saveStatus(page)).toContainText('1 proposal not yet applied');
    });

    await test.step('a decision the server refuses leaves the article alone, with what was typed meanwhile, and is sent again', async () => {
      const shortened = 'I kept going without';
      await card('Make it shorter.').getByRole('button', { name: 'Fix this' }).click();
      await expect(card('Make it shorter.')).toContainText('Proposed', { timeout: 60_000 });
      let refuse = true;
      await page.route('**/api/projects/*/articles/*/proposals/decisions', async (route) => {
        if (!refuse) return route.continue();
        // Held back a moment, so that there is time to type while the request is out.
        await new Promise((resolve) => setTimeout(resolve, 600));
        return route.fulfill({ status: 409, contentType: 'application/json', body: JSON.stringify({ detail: 'That edit was already decided.' }) });
      });

      await card('Make it shorter.').getByRole('button', { name: 'Accept' }).click();
      await article(page).focus();
      await page.keyboard.press('Control+Home');
      await page.keyboard.type('Typed meanwhile. ');

      await expect(card('Make it shorter.')).toContainText('Not saved');
      await expect(card('Make it shorter.')).toContainText('That edit was already decided.');
      await expect(article(page)).toContainText('Typed meanwhile.');
      await expect(article(page)).toContainText(`The old index was quick. ${shortened}`);
      await expect(article(page)).not.toContainText(SECOND);

      refuse = false;
      await card('Make it shorter.').getByRole('button', { name: 'Try again' }).click();

      await expect(card('Make it shorter.')).toContainText('Applied');
      await expect(article(page)).toContainText('Typed meanwhile.');
      await page.unroute('**/api/projects/*/articles/*/proposals/decisions');
    });
  } finally {
    await cleanUp(page, projectId);
  }
});
