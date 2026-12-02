/**
 * The editor's review, in a real browser against the real API and its worker, with a small fake model behind the
 * connection that plays the editor: the writer finishes an article of three paragraphs under a heading, gives the editor
 * a line and asks for a review. The verdict and four notes come back. The writer accepts one note (which becomes a
 * comment on its passage, beside the text and in the Comments tab), adjusts another before accepting it, discards a
 * third, finds all of it kept over a reload, takes the discard back, and asks for a fix for the accepted comment, which
 * the model answers with a proposal that the article does not take until it is accepted. Two of the four notes are ones the
 * article should not be published without, and the tab counts only those. Once every note is decided the writer asks again:
 * the editor is told the first round and what was decided, and answers that the article can be published, round 2, with
 * one optional note; the model calls show what it was told.
 */
import type { Server } from 'node:http';

import { expect, test, type Page } from '@playwright/test';

import { REVIEW_NOTE_BODIES, REVIEW_NOTE_LATER, REVIEW_SUMMARY, REVIEW_SUMMARY_LATER, startFakeModelEndpoint } from './fakeModelEndpoint';
import { article, saveStatus, signedIn } from './helpers';

const PORT = 8076;
const HEADING = 'Run on the new index';
const FIRST = 'We moved the retrieval suite to the new index last week.';
const FIGURE = '6 of 10 tests passed';
const PARAGRAPHS = [`${FIRST} Then we compared the pass rates.`, `The old index was quick. ${FIGURE}. I read that as a decent first result.`, 'I kept going without checking much. The closing weeks went on tuning.'];
const LINE = 'For engineers. Be strict about length.';
const ADDED = ' Say which run.';
/** What the scripted model makes of a passage it is asked to fix: its first words. */
const SHORTENED = 'We moved the retrieval.';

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

test('the model reviews the article as an editor; its notes are accepted, adjusted and discarded, kept over a reload, and an accepted one is fixed', async ({ page }) => {
  await signedIn(page);
  const notes = page.getByRole('region', { name: 'Notes from the editor' });
  const comments = page.getByRole('region', { name: 'Comments', exact: true });
  const note = (words: string) => notes.getByRole('listitem').filter({ hasText: words });
  const decided = notes.getByRole('list', { name: 'Decided notes' });
  const commentCard = (words: string) => comments.getByRole('listitem').filter({ hasText: words });
  const reviewTab = page.getByRole('tab', { name: /^Review/ });
  let projectId: string | null = null;

  try {
    await test.step('a model connection is saved, and an article is written in a new project', async () => {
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

      await expect(page.getByRole('button', { name: 'Review article' })).toBeDisabled();
      await expect(page.getByRole('button', { name: 'Review article' })).toHaveAttribute('title', 'There is nothing to review yet. Write or draft the article first.');

      await article(page).click();
      await page.keyboard.type(`## ${HEADING}`);
      await page.keyboard.press('Enter');
      for (const paragraph of PARAGRAPHS) {
        await page.keyboard.type(paragraph);
        await page.keyboard.press('Enter');
      }
      await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });
      await expect(article(page).getByRole('heading', { name: HEADING })).toBeVisible();
      await expect(reviewTab).toHaveText('Review · 0');
    });

    await test.step('the editor is asked for a review, with a line, and says whether the article is ready', async () => {
      await page.getByRole('button', { name: 'Review article' }).click();
      const form = page.getByRole('dialog', { name: 'Review the article' });
      await expect(form.getByText('Sends the article and this line to your model endpoint. Nothing changes in the article.')).toBeVisible();
      await form.getByRole('textbox', { name: /A line for your editor/ }).fill(LINE);
      await form.getByRole('button', { name: 'Start review' }).click();

      await expect(reviewTab).toHaveAttribute('aria-selected', 'true');
      await expect(notes.getByText('Nearly ready: a few things to settle first.')).toBeVisible({ timeout: 60_000 });
      await expect(notes.getByText(REVIEW_SUMMARY)).toBeVisible();
      await expect(notes.getByText(`Your line for the editor: ${LINE}`)).toBeVisible();
      await expect(reviewTab).toHaveText('Review · 2');
      await expect(notes.getByRole('listitem').filter({ hasText: 'Clarity' })).toContainText(REVIEW_NOTE_BODIES.clarity);
      await expect(note(REVIEW_NOTE_BODIES.language)).toContainText(`On: ${FIGURE}`);
      await expect(note(REVIEW_NOTE_BODIES.structure)).toContainText('On the whole article');
      await expect(article(page).locator('.comment-mark')).toHaveCount(0);
      await expect(notes.getByText('Round 1')).toBeVisible();
      await expect(notes.getByRole('region', { name: 'To settle before publishing (2)' })).toContainText(REVIEW_NOTE_BODIES.structure);
      await expect(notes.getByRole('region', { name: 'Optional (2)' })).toContainText(REVIEW_NOTE_BODIES.style);
    });

    await test.step('choosing a passage shows it in the article', async () => {
      await note(REVIEW_NOTE_BODIES.language).getByRole('button', { name: `On: ${FIGURE}` }).click();

      await expect(article(page).locator('.passage-flash')).toHaveText(FIGURE);
      await expect(article(page).locator('.passage-flash')).toHaveCount(0, { timeout: 10_000 });
    });

    await test.step('accepting a note makes a comment on its passage', async () => {
      await note(REVIEW_NOTE_BODIES.clarity).getByRole('button', { name: 'Accept' }).click();

      await expect(article(page).locator('.comment-mark')).toHaveText(FIRST);
      await expect(page.getByRole('tab', { name: /^Comments/ })).toHaveText('Comments · 1');
      await expect(reviewTab).toHaveText('Review · 1');
      await expect(notes.getByRole('button', { name: '1 accepted' })).toBeVisible();
      await expect(note(REVIEW_NOTE_BODIES.clarity)).toHaveCount(0);
    });

    await test.step('an adjusted note is accepted with the writer\'s own words', async () => {
      await note(REVIEW_NOTE_BODIES.language).getByRole('button', { name: 'Adjust' }).click();
      const field = note(REVIEW_NOTE_BODIES.language).getByRole('textbox', { name: 'Adjust the language note' });
      await expect(field).toBeFocused();
      await page.keyboard.press('Control+End');
      await page.keyboard.type(ADDED);
      await note(REVIEW_NOTE_BODIES.language).getByRole('button', { name: 'Save' }).click();

      await expect(article(page).locator('.comment-mark', { hasText: FIGURE })).toBeVisible();
      await expect(page.getByRole('tab', { name: /^Comments/ })).toHaveText('Comments · 2');
      await expect(notes.getByRole('button', { name: '2 accepted' })).toBeVisible();
    });

    await test.step('a note can be discarded', async () => {
      await note(REVIEW_NOTE_BODIES.style).getByRole('button', { name: 'Discard' }).click();

      await expect(notes.getByRole('button', { name: '2 accepted, 1 discarded' })).toBeVisible();
      await expect(reviewTab).toHaveText('Review · 1');
      await expect(note(REVIEW_NOTE_BODIES.structure).getByRole('button', { name: 'Accept' })).toBeFocused();
    });

    await test.step('what was decided is kept over a reload, and the comments are in the Comments tab', async () => {
      await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });
      await page.reload();

      await expect(reviewTab).toHaveText('Review · 1', { timeout: 15_000 });
      await reviewTab.click();
      await expect(notes.getByText('Nearly ready: a few things to settle first.')).toBeVisible();
      await expect(notes.getByRole('button', { name: '2 accepted, 1 discarded' })).toBeVisible();
      await expect(note(REVIEW_NOTE_BODIES.structure)).toBeVisible();
      await expect(article(page).locator('.comment-mark')).toHaveCount(2);

      await page.getByRole('tab', { name: /^Comments/ }).click();
      await expect(commentCard(REVIEW_NOTE_BODIES.clarity)).toContainText('Pending');
      await expect(commentCard(`${REVIEW_NOTE_BODIES.language}${ADDED}`)).toContainText('Pending');
    });

    await test.step('a discarded note is taken back', async () => {
      await reviewTab.click();
      await notes.getByRole('button', { name: '2 accepted, 1 discarded' }).click();
      await decided.getByRole('listitem').filter({ hasText: REVIEW_NOTE_BODIES.style }).getByRole('button', { name: 'Undo' }).click();

      await expect(note(REVIEW_NOTE_BODIES.style).getByRole('button', { name: 'Accept' })).toBeVisible();
      await expect(reviewTab).toHaveText('Review · 1');
      await expect(notes.getByRole('button', { name: '2 accepted' })).toBeVisible();
    });

    await test.step('Fix this on an accepted comment brings a proposal into the article, which stays as written until it is accepted', async () => {
      await page.getByRole('tab', { name: /^Comments/ }).click();
      await commentCard(REVIEW_NOTE_BODIES.clarity).getByRole('button', { name: 'Fix this' }).click();

      await expect(commentCard(REVIEW_NOTE_BODIES.clarity)).toContainText('Proposed', { timeout: 60_000 });
      await expect(article(page).locator('.proposal-removed')).toHaveText(FIRST);
      await expect(article(page).locator('ins.proposal__added')).toHaveText(SHORTENED);
      await expect(saveStatus(page)).toContainText('1 proposal not yet applied');
      await expect(article(page)).toContainText(FIRST);
    });

    await test.step('every note of the first round is decided, and the editor, asked again, is told the round and answers that the article can be published', async () => {
      await reviewTab.click();
      await note(REVIEW_NOTE_BODIES.style).getByRole('button', { name: 'Discard' }).click();
      await note(REVIEW_NOTE_BODIES.structure).getByRole('button', { name: 'Accept' }).click();
      await expect(notes.getByText('Every note has been decided.')).toBeVisible();
      await expect(reviewTab).toHaveText('Review · 0');

      await notes.getByRole('button', { name: 'Review again' }).click();
      const form = page.getByRole('dialog', { name: 'Review the article' });
      await expect(form.getByText(/The editor is told what it noted before and what you did with it/)).toBeVisible();
      await expect(form.getByRole('checkbox', { name: 'Start over, without the earlier rounds' })).not.toBeChecked();
      await form.getByRole('button', { name: 'Start review' }).click();

      await expect(notes.getByText('Ready to publish.')).toBeVisible({ timeout: 60_000 });
      await expect(notes.getByText('Round 2')).toBeVisible();
      await expect(notes.getByText(REVIEW_SUMMARY_LATER)).toBeVisible();
      await expect(notes.getByText('The notes below are optional.')).toBeVisible();
      await expect(notes.getByRole('region', { name: 'Optional (1)' })).toContainText(REVIEW_NOTE_LATER);
      await expect(notes.getByRole('region', { name: /^To settle/ })).toHaveCount(0);
      await expect(reviewTab).toHaveText('Review');
    });

    await test.step('the model calls show that the editor was told the first round and what the writer did about its notes', async () => {
      await notes.getByRole('link', { name: 'Show model calls' }).click();
      await page.getByRole('link', { name: 'Review', exact: true }).first().click();
      await page.getByRole('link', { name: 'Call 1' }).click();

      const messages = page.getByRole('list', { name: 'Messages sent' });
      await expect(messages).toContainText('Round 1, verdict "nearly_ready"');
      await expect(messages).toContainText('the writer decided against this');
      await expect(messages).toContainText('the writer took this up and has not changed the text yet');
    });
  } finally {
    await cleanUp(page, projectId);
  }
});
