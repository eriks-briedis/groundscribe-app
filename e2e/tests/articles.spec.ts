/**
 * Several articles in one project, in a real browser against the real API and its worker, with the small fake
 * model of the claims spec behind the connection: two articles rest on the same source, each with its own text,
 * claim and comment; replacing the source marks the claims of both for a new check; an article is copied,
 * renamed and deleted while the source stays; and the old address of the editor still leads to an article.
 */
import type { Server } from 'node:http';

import { expect, test, type Page } from '@playwright/test';

import { startFakeModelEndpoint } from './fakeModelEndpoint';
import { article, saveStatus, signedIn } from './helpers';

const PORT = 8071;
const NOTES = ['## Run on the new index', '', 'Suite: retrieval-v2. 6 of 10 tests passed.', '', 'Reranker was on for this run.', ''].join('\n');
const NOTES_CHANGED = NOTES.replace('6 of 10 tests passed', '7 of 10 tests passed');
const FIRST = 'First look';
const SECOND = 'Second look';
const THIRD = 'Third look';
const FIRST_TEXT = 'We moved the suite last week. 6 of 10 tests passed. I read that as a decent first result.';
const SECOND_TEXT = 'The suite ran again this morning. 6 of 10 tests passed. That is where the numbers stand.';
const FIRST_COMMENT = 'Say which index it was.';
const SECOND_COMMENT = 'Name the suite here.';

test.use({ viewport: { width: 1680, height: 1000 } });
// Two checks, a source read again in the background and many screens: more than the usual half minute.
test.setTimeout(150_000);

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

test('two articles rest on the same source, each with its own claims and comments, and the project page keeps them', async ({ page }) => {
  await signedIn(page);
  const rail = page.getByRole('complementary').first();
  const margin = page.getByRole('region', { name: 'Comments beside the text' });
  const articles = page.getByRole('list', { name: 'Articles' });
  const sourceList = page.getByRole('list', { name: 'Sources' });
  const claim = (state: string) => article(page).locator(`.claim--${state}`, { hasText: /\d of 10 tests passed/ });
  const articleRow = (title: string) => articles.getByRole('listitem').filter({ has: page.getByRole('link', { name: title, exact: true }) });
  let projectId: string | null = null;
  let firstId: string | null = null;
  let secondId: string | null = null;

  /** Writes a heading and a paragraph into the article that is open, and comments on the words `commented`. */
  async function write(title: string, text: string, commented: string, comment: string) {
    await article(page).click();
    await page.keyboard.type(`# ${title}`);
    await page.keyboard.press('Enter');
    await page.keyboard.type(text);
    await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });
    await select(page, commented);
    await margin.getByRole('button', { name: 'Comment on selection' }).click();
    await page.keyboard.type(comment);
    await page.keyboard.press('Control+Enter');
    await expect(margin.getByRole('listitem').filter({ hasText: comment })).toBeVisible();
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

    await test.step('a project opens in its first article, the source is added, and the article is written, checked and commented', async () => {
      await page.getByRole('link', { name: 'Projects' }).click();
      await page.getByRole('button', { name: 'New project' }).first().click();
      await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
      [, projectId = null, firstId = null] = /\/projects\/([^/]+)\/articles\/([^/]+)\/editor$/.exec(page.url()) ?? [];
      await rail.locator('input[type="file"]').setInputFiles({ name: 'eval-run-notes.md', mimeType: 'text/markdown', buffer: Buffer.from(NOTES) });
      await expect(rail.getByRole('link', { name: 'eval-run-notes.md' })).toBeVisible();
      await expect(rail.getByText('No sources yet. Add a source to check claims.')).toHaveCount(0, { timeout: 30_000 });

      await write(FIRST, FIRST_TEXT, 'We moved the suite last week.', FIRST_COMMENT);
      await rail.getByRole('button', { name: 'Check now' }).click();
      await expect(claim('evidence')).toHaveText('6 of 10 tests passed', { timeout: 60_000 });
    });

    await test.step('the switcher is reached from the keyboard and makes a second article, which has nothing of the first', async () => {
      const switcher = page.getByRole('button', { name: 'Switch article' });
      await switcher.focus();
      await page.keyboard.press('ArrowDown');
      const menu = page.getByRole('menu', { name: 'Switch article' });
      await expect(menu.getByRole('menuitem', { name: FIRST })).toHaveAttribute('aria-current', 'page');
      await page.keyboard.press('End');
      await expect(menu.getByRole('menuitem', { name: 'New article' })).toBeFocused();
      await page.keyboard.press('Enter');

      await expect(page).not.toHaveURL(new RegExp(`/articles/${firstId}/editor$`));
      await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
      secondId = /\/articles\/([^/]+)\/editor$/.exec(page.url())?.[1] ?? null;
      await expect(article(page)).not.toContainText(FIRST_TEXT);
      await expect(rail.getByText('No factual claims marked yet.')).toBeVisible();
      await expect(rail.getByRole('link', { name: 'eval-run-notes.md' })).toBeVisible();
    });

    await test.step('the second article has its own text, claim and comment on the same source', async () => {
      await write(SECOND, SECOND_TEXT, 'The suite ran again this morning.', SECOND_COMMENT);
      await rail.getByRole('button', { name: 'Check now' }).click();
      await expect(claim('evidence')).toHaveText('6 of 10 tests passed', { timeout: 60_000 });
      await expect(margin.getByRole('listitem').filter({ hasText: FIRST_COMMENT })).toHaveCount(0);
      await expect(page.getByRole('button', { name: SECOND, exact: true })).toBeVisible();
    });

    await test.step('the switcher lists both articles and moves to the first, whose text and comment are still its own', async () => {
      await page.getByRole('button', { name: 'Switch article' }).click();
      const menu = page.getByRole('menu', { name: 'Switch article' });
      await expect(menu.getByRole('menuitem', { name: SECOND })).toHaveAttribute('aria-current', 'page');
      await menu.getByRole('menuitem', { name: FIRST }).click();

      await expect(page).toHaveURL(new RegExp(`/articles/${firstId}/editor$`));
      await expect(article(page)).toContainText(FIRST_TEXT);
      await expect(article(page)).not.toContainText(SECOND_TEXT);
      await expect(claim('evidence')).toHaveText('6 of 10 tests passed');
      await expect(margin.getByRole('listitem').filter({ hasText: FIRST_COMMENT })).toBeVisible();
      await expect(margin.getByRole('listitem').filter({ hasText: SECOND_COMMENT })).toHaveCount(0);
    });

    await test.step('the project is named after its first article, whose name leads to the project page, which lists both articles with their words', async () => {
      await page.getByRole('banner').getByRole('link', { name: FIRST, exact: true }).click();

      await expect(page).toHaveURL(new RegExp(`/projects/${projectId}$`));
      await expect(page.getByRole('heading', { name: 'Articles', level: 2 })).toBeVisible();
      await expect(articleRow(FIRST)).toContainText('words');
      await expect(articleRow(FIRST)).toContainText('1 open comment');
      await expect(articleRow(SECOND)).toContainText('1 open comment');
      await expect(page.getByRole('heading', { name: 'Sources', level: 2 })).toBeVisible();
      await expect(page.getByText('1 source', { exact: true })).toBeVisible();
    });

    await test.step('the model calls of one article are told from the other\'s', async () => {
      await page.getByRole('link', { name: `Open ${FIRST}` }).click();
      await rail.getByRole('link', { name: 'Model calls' }).click();

      await expect(page).toHaveURL(new RegExp(`/projects/${projectId}/model-calls\\?article=${firstId}$`));
      const rows = page.getByRole('table', { name: 'Model calls' }).getByRole('row');
      await expect(rows.filter({ hasText: FIRST }).first()).toBeVisible();
      await expect(rows.filter({ hasText: SECOND })).toHaveCount(0);
      await page.getByLabel('Article').selectOption({ label: 'All articles' });
      await expect(rows.filter({ hasText: SECOND }).first()).toBeVisible();
      await expect(rows.filter({ hasText: FIRST }).first()).toBeVisible();
    });

    await test.step('removing the source asks, and names both articles that rest on it', async () => {
      await page.getByRole('banner').getByRole('link', { name: 'Sources' }).click();
      await page.getByRole('button', { name: 'More actions for eval-run-notes.md' }).click();
      await page.getByRole('menuitem', { name: 'Remove' }).click();
      const dialog = page.getByRole('dialog', { name: 'Remove this source?' });
      await expect(dialog).toContainText('Used by:');
      await expect(dialog).toContainText(FIRST);
      await expect(dialog).toContainText(SECOND);
      await expect(dialog).toContainText('will need rechecking');
      await dialog.getByRole('button', { name: 'Cancel' }).click();
      await expect(sourceList.getByRole('button', { name: 'eval-run-notes.md', exact: true })).toBeVisible();
    });

    await test.step('replacing the source with changed text flags the claims of both articles', async () => {
      await sourceList
        .getByRole('listitem')
        .filter({ has: page.getByRole('button', { name: 'eval-run-notes.md', exact: true }) })
        .locator('input[type="file"]')
        .setInputFiles({ name: 'eval-run-notes.md', mimeType: 'text/markdown', buffer: Buffer.from(NOTES_CHANGED) });
      await expect(page.getByLabel('Text of the selected source').getByText(/7 of 10 tests passed/)).toBeVisible({ timeout: 20_000 });

      await page.getByRole('banner').getByRole('link', { name: 'Articles' }).click();
      await expect(articleRow(FIRST)).toContainText('1 to recheck', { timeout: 20_000 });
      await expect(articleRow(SECOND)).toContainText('1 to recheck');

      await page.getByRole('link', { name: `Open ${FIRST}` }).click();
      await expect(claim('recheck')).toHaveText('6 of 10 tests passed', { timeout: 15_000 });
      await page.getByRole('button', { name: 'Switch article' }).click();
      await page.getByRole('menuitem', { name: SECOND }).click();
      await expect(page).toHaveURL(new RegExp(`/articles/${secondId}/editor$`));
      await expect(claim('recheck')).toHaveText('6 of 10 tests passed', { timeout: 15_000 });
    });

    await test.step('an article is copied, with its text and nothing else, and the copy is renamed', async () => {
      await page.getByRole('banner').getByRole('link', { name: 'Articles' }).click();
      await page.getByRole('button', { name: `Duplicate ${FIRST}` }).click();
      await expect(articleRow(`${FIRST} (copy)`)).toBeVisible();
      await expect(articles.getByRole('listitem')).toHaveCount(3);

      await page.getByRole('button', { name: `Rename ${FIRST} (copy)` }).click();
      await page.getByRole('textbox', { name: `Title of ${FIRST} (copy)` }).fill(THIRD);
      await page.getByRole('button', { name: 'Save' }).click();
      await expect(articleRow(THIRD)).toBeVisible();

      await page.getByRole('link', { name: `Open ${THIRD}` }).click();
      await expect(article(page)).toContainText(FIRST_TEXT);
      await expect(page.getByRole('button', { name: THIRD, exact: true })).toBeVisible();
      await expect(rail.getByText('No factual claims marked yet.')).toBeVisible();
      await expect(margin.getByRole('listitem')).toHaveCount(0);
      await expect(page).toHaveTitle(`${THIRD} · GroundScribe`);
    });

    await test.step('the old address of the editor leads to the article saved last, and keeps its query', async () => {
      const thirdId = /\/articles\/([^/]+)\/editor$/.exec(page.url())?.[1] ?? '';
      await page.goto(`/projects/${projectId}/editor`);
      await expect(page).toHaveURL(new RegExp(`/projects/${projectId}/articles/${thirdId}/editor$`));
      await expect(article(page)).toContainText(FIRST_TEXT);

      await page.goto(`/projects/${projectId}/versions?rev=1`);
      await expect(page).toHaveURL(new RegExp(`/projects/${projectId}/articles/${thirdId}/versions\\?rev=1$`));
      await expect(page.getByRole('heading', { name: 'Versions', level: 1 })).toBeVisible();
    });

    await test.step('deleting an article asks first, says the sources stay, and leaves the other articles and the source', async () => {
      await page.goto(`/projects/${projectId}`);
      await page.getByRole('button', { name: `Delete ${SECOND}` }).click();
      const dialog = page.getByRole('dialog', { name: 'Delete this article?' });
      await expect(dialog).toContainText("The project's sources stay.");
      await dialog.getByRole('button', { name: 'Delete article' }).click();

      await expect(articleRow(SECOND)).toHaveCount(0);
      await expect(articleRow(FIRST)).toBeVisible();
      await expect(articleRow(THIRD)).toBeVisible();
      await expect(page.getByText('1 source', { exact: true })).toBeVisible();
      await page.getByRole('link', { name: 'Open Sources' }).click();
      await expect(sourceList.getByRole('button', { name: 'eval-run-notes.md', exact: true })).toBeVisible();

      await page.goto(`/projects/${projectId}/articles/${secondId}/editor`);
      await expect(page.getByRole('heading', { name: 'Page not found', level: 1 })).toBeVisible();
    });

    await test.step('the Sources page asks which article a source becomes when the project has several, and offers a new one', async () => {
      await page.goto(`/projects/${projectId}/sources`);
      await page.getByRole('button', { name: 'More actions for eval-run-notes.md' }).click();
      await page.getByRole('menuitem', { name: 'Use as existing draft' }).click();
      await page.getByRole('dialog', { name: 'Use as an existing draft?' }).getByRole('button', { name: 'Use as draft' }).click();
      await page.getByRole('button', { name: 'Open eval-run-notes.md in the editor as an article' }).click();
      const dialog = page.getByRole('dialog', { name: 'Which article?' });
      await expect(dialog.getByRole('button', { name: FIRST })).toBeVisible();
      await expect(dialog.getByRole('button', { name: THIRD })).toBeVisible();
      await dialog.getByRole('button', { name: 'New article' }).click();

      await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
      await expect(article(page)).toContainText('7 of 10 tests passed');
    });

    await test.step('a project may be left with no article, which its page says, and the old address then leads to the project page', async () => {
      await page.goto(`/projects/${projectId}`);
      for (const title of [FIRST, THIRD, 'Run on the new index']) {
        await page.getByRole('button', { name: `Delete ${title}` }).click();
        await page.getByRole('dialog', { name: 'Delete this article?' }).getByRole('button', { name: 'Delete article' }).click();
        await expect(articleRow(title)).toHaveCount(0);
      }

      await expect(page.getByRole('heading', { name: 'No articles yet.' })).toBeVisible();
      await page.goto(`/projects/${projectId}/editor`);
      await expect(page).toHaveURL(new RegExp(`/projects/${projectId}$`));
      await page.getByRole('button', { name: 'New article' }).first().click();
      await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
      await expect(rail.getByRole('link', { name: 'eval-run-notes.md' })).toBeVisible();
    });
  } finally {
    await cleanUp(page, projectId);
  }
});
