// Takes the README screenshots from the running application.
//
//   node shoot.mjs <web url> <fake model port> <output directory>
//
// It expects a fresh installation (no account yet) and a fake model endpoint on the given port
// (fake-model.mjs); run.sh starts both. It signs in as the administrator, creates a Writer account,
// saves the fake endpoint as Writer's model connection, and builds the demo project of demo.mjs
// through the web app: sources, a draft from a brief, a claim check, the editor's review, comments
// with proposed edits, a table from a source, two more articles. Nothing here is real data.
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';

import { chromium } from '@playwright/test';

import * as demo from './demo.mjs';

const [WEB, FAKE_PORT, OUT] = process.argv.slice(2);
if (!WEB || !FAKE_PORT || !OUT) {
  console.error('usage: node shoot.mjs <web url> <fake model port> <output directory>');
  process.exit(2);
}

const WIDTH = 1440;
const HEIGHT = 1160;
const SCALE = 1.5;
const ADMIN_PASSWORD = 'demo administrator passphrase';
const WRITER_PASSWORD = 'demo writer passphrase';

await mkdir(resolve(OUT), { recursive: true });
const browser = await chromium.launch();
const problems = [];

/** A browser window of the size every screenshot has: light theme, twice the pixel density. */
async function window(options = {}) {
  const context = await browser.newContext({ viewport: { width: WIDTH, height: HEIGHT }, deviceScaleFactor: SCALE, colorScheme: 'light', ...options });
  const page = await context.newPage();
  page.on('console', (m) => m.type() === 'error' && problems.push(`[console] ${m.text()}`));
  page.on('pageerror', (e) => problems.push(`[pageerror] ${e.message}`));
  page.on('response', (r) => r.status() >= 400 && problems.push(`[${r.status()}] ${r.request().method()} ${r.url()}`));
  return { context, page };
}

const article = (page) => page.getByRole('textbox', { name: 'Article' });
const file = (name, content, mimeType) => ({ name, mimeType, buffer: Buffer.from(content) });

// 1. The administrator creates the Writer account; Writer opens the setup link and owns everything after.
const admin = await window({ permissions: ['clipboard-read', 'clipboard-write'] });
await admin.page.goto(`${WEB}/`);
await admin.page.waitForURL(/\/setup$/);
await admin.page.getByLabel('Display name').fill('Admin');
await admin.page.getByLabel('Sign-in name').fill('admin');
await admin.page.getByLabel('Password', { exact: true }).fill(ADMIN_PASSWORD);
await admin.page.getByLabel('Repeat password', { exact: true }).fill(ADMIN_PASSWORD);
await admin.page.getByLabel('Repeat password', { exact: true }).press('Enter');
await admin.page.waitForURL(/\/projects$/);
await admin.page.getByRole('link', { name: 'Settings' }).click();
await admin.page.getByRole('navigation', { name: 'Settings' }).getByRole('link', { name: 'Accounts' }).click();
await admin.page.getByLabel('Display name').fill('Writer');
await admin.page.getByLabel('Sign-in name').fill('writer');
await admin.page.getByRole('button', { name: 'Create account' }).click();
await admin.page.getByRole('button', { name: 'Copy link' }).click();
const setupLink = await admin.page.evaluate(() => navigator.clipboard.readText());
await admin.context.close();

const { page } = await window();
await page.goto(setupLink);
await page.getByLabel('Password', { exact: true }).fill(WRITER_PASSWORD);
await page.getByLabel('Repeat password', { exact: true }).fill(WRITER_PASSWORD);
await page.getByLabel('Repeat password', { exact: true }).press('Enter');
await page.waitForURL(/\/projects$/);

/** Saves a screenshot of the viewport, or of its top `height` pixels for a short page. */
async function shot(name, height) {
  await page.mouse.move(1, 1);
  await page.evaluate(() => document.activeElement instanceof HTMLElement && document.activeElement.blur());
  await page.waitForTimeout(300);
  await page.screenshot({ path: resolve(OUT, `${name}.png`), ...(height ? { clip: { x: 0, y: 0, width: WIDTH, height } } : {}) });
  console.log('saved', name);
}

/** Selects `wanted` the way a mouse drag would leave it, inside the focused article. */
async function select(wanted) {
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

/** The bar that offers a check again; put away where it would sit over the screenshot. */
async function putAwayCheckBar() {
  const bar = page.getByRole('group', { name: 'Claims waiting for a check' });
  if (await bar.count()) await bar.getByRole('button').last().click();
}

// 2. The model connection: the fake endpoint, tested and saved.
await page.goto(`${WEB}/settings/model`);
await page.getByLabel('Base URL').fill(`http://127.0.0.1:${FAKE_PORT}/v1`);
await page.getByLabel(/^API key/).fill('sk-test-1234');
await page.getByLabel('Model identifier').fill('example-model');
await page.getByRole('button', { name: 'Test connection' }).click();
await page.getByText('This connection works.').waitFor({ timeout: 60_000 });
await page.getByRole('button', { name: 'Save', exact: true }).click();
await page.getByText('Saved.').waitFor();

// 3. A project with its sources.
await page.goto(`${WEB}/projects`);
await page.getByRole('button', { name: 'New project' }).first().click();
await page.waitForURL(/editor$/);
const [, projectId, firstId] = /projects\/([^/]+)\/articles\/([^/]+)\/editor/.exec(page.url());
const base = `${WEB}/projects/${projectId}`;

await page.goto(base);
await page.locator('.project-name').click();
await page.getByRole('textbox', { name: 'Project name' }).fill(demo.PROJECT);
await page.getByRole('textbox', { name: 'Project name' }).press('Enter');
await page.getByRole('button', { name: demo.PROJECT }).waitFor();

await page.goto(`${base}/sources`);
await page.locator('.drop-zone input[type="file"]').setInputFiles([
  file('eval-run-notes.md', demo.EVAL_RUN_NOTES, 'text/markdown'),
  file('results.csv', demo.RESULTS_CSV, 'text/csv'),
  file('design-notes.md', demo.DESIGN_NOTES, 'text/markdown'),
]);
await page.getByText('Ready, addressable by row').waitFor({ timeout: 30_000 });
await page.getByText('Ready, addressable by line').first().waitFor();
await page.waitForTimeout(2500);
await page.getByRole('button', { name: 'eval-run-notes.md', exact: true }).click();
await page.getByText('Original text, revision 1.').waitFor();
await page.waitForTimeout(500);
await shot('sources', 820);

// 4. The brief, and the draft it makes, which is checked against the sources when it arrives.
async function brief(id) {
  await page.goto(`${base}/articles/${id}/draft`);
  return page.getByRole('textbox', { name: 'What should the article say?' });
}
async function generated(title) {
  await page.getByRole('button', { name: 'Generate draft' }).click();
  await page.waitForURL(/editor$/);
  await article(page).getByRole('heading', { name: title }).waitFor({ timeout: 60_000 });
  await page.getByText(/Saved, revision \d+/).waitFor({ timeout: 20_000 });
  await page.getByText(/Checked at revision \d+/).waitFor({ timeout: 60_000 });
  await page.waitForTimeout(2500);
}
await (await brief(firstId)).fill(demo.POINTERS_1);
await page.getByRole('textbox', { name: /Your own reactions/ }).fill(demo.NOTES_1);
await page.getByRole('textbox', { name: /Intended reader/ }).fill('Engineers who run retrieval evals for a RAG pipeline');
await page.getByRole('radio', { name: /Short/ }).check();
await page.getByRole('textbox', { name: /Voice guidance/ }).fill('Plain and first person. Short sentences. No hype.');
await shot('draft-brief', 980);
await generated('Notes on a failed retrieval eval');

// 5. Claims by state, and the evidence for the selected one.
await page.reload();
await article(page).waitFor();
await page.waitForTimeout(1500);
const dismiss = page.getByRole('button', { name: 'Dismiss' });
if (await dismiss.count()) await dismiss.click();
await article(page).locator('.claim--evidence', { hasText: '8 of 12 tests passed' }).click();
await page.getByRole('complementary', { name: 'Evidence' }).waitFor();
await page.waitForTimeout(800);
await shot('claims-evidence');

// 6. The editor's review, with a line for the editor, before anything is accepted.
await page.getByRole('button', { name: 'Review article' }).click();
const form = page.getByRole('dialog', { name: 'Review the article' });
await form.getByRole('textbox', { name: /A line for your editor/ }).fill('For engineers. Be strict about length.');
await form.getByRole('button', { name: 'Start review' }).click();
await page.getByRole('region', { name: 'Notes from the editor' }).getByText('Nearly ready: a few things to settle first.').waitFor({ timeout: 60_000 });
await page.waitForTimeout(1500);
await putAwayCheckBar();
await shot('editorial-review');

// 7. Two comments, each with an edit proposed by the model and not yet accepted. The left rail is folded
// so that the window has room for the comments beside the text.
await page.getByRole('tab', { name: /^Comments/ }).click();
const comments = page.getByRole('region', { name: 'Comments', exact: true });
const card = (words) => comments.getByRole('listitem').filter({ hasText: words });
async function comment(on, instruction) {
  const box = page.getByRole('form', { name: 'New comment' });
  await select(on);
  await page.getByRole('toolbar', { name: 'Formatting' }).getByRole('button', { name: 'Comment on selection' }).click();
  await box.getByRole('textbox', { name: 'New comment on the selection' }).waitFor();
  await page.keyboard.type(instruction);
  await box.getByRole('button', { name: 'Add comment' }).click();
  await card(instruction).waitFor();
}
await comment('We moved our retrieval suite to the new index last week and expected a routine comparison.', 'Lead with what went wrong.');
await comment('The median latency fell to 310 ms per query', 'Use the latency figure from the run notes.');
for (const words of ['Lead with what went wrong.', 'Use the latency figure from the run notes.']) {
  await card(words).getByRole('button', { name: 'Fix this' }).click();
  await card(words).getByText('Proposed').waitFor({ timeout: 60_000 });
}
await page.waitForTimeout(1000);
await putAwayCheckBar();
await page.getByRole('button', { name: 'Collapse claims and sources' }).click();
await page.waitForTimeout(800);
await shot('comments-edits');
await page.getByRole('button', { name: 'Expand claims and sources' }).click();

// 8. A second article, drafted from its own brief, and a table from results.csv in it.
async function newArticle(from) {
  await page.goto(`${base}/articles/${from}/editor`);
  await article(page).waitFor();
  await page.getByRole('button', { name: 'Switch article' }).click();
  await page.getByRole('menu', { name: 'Switch article' }).getByRole('menuitem', { name: 'New article' }).click();
  await page.waitForURL((url) => /\/articles\/[^/]+\/editor$/.test(url.pathname) && !url.pathname.includes(from));
  return /articles\/([^/]+)\/editor/.exec(page.url())[1];
}
const secondId = await newArticle(firstId);
await (await brief(secondId)).fill(demo.POINTERS_2);
await page.getByRole('radio', { name: /Short/ }).check();
await generated('What we changed in the reranker');

await page.goto(`${base}/sources`);
await page.getByRole('button', { name: 'results.csv', exact: true }).click();
await page.getByText('A table of 12 rows.').waitFor();
await page.getByRole('button', { name: 'Insert as table' }).click();
await page.getByRole('dialog', { name: 'Which article?' }).getByRole('button', { name: 'What we changed in the reranker' }).click();
const dialog = page.getByRole('dialog', { name: 'Table from a source' });
await dialog.getByText(/The table has \d+ rows/).waitFor();
for (const column of ['type', 'passed', 'latency_ms']) await dialog.getByRole('checkbox', { name: column, exact: true }).uncheck();
await dialog.getByLabel('Heading for question').fill('Question');
await dialog.getByLabel('Heading for hops').fill('Hops');
await dialog.getByLabel('Heading for top_rank').fill('Top rank');
await dialog.getByRole('radio', { name: 'Rows with certain words in a column' }).check();
await dialog.getByLabel('Column', { exact: true }).selectOption('hops');
await dialog.getByLabel('Contains', { exact: true }).fill('3');
await dialog.getByText('The table has 2 rows and 3 columns.').waitFor();
await dialog.getByLabel('Heading for question').scrollIntoViewIfNeeded();
await page.waitForTimeout(600);
await shot('table-from-source');
await dialog.getByRole('button', { name: 'Insert table' }).click();
await page.waitForURL(/editor$/);
await page.getByRole('group', { name: 'Where this table is from' }).waitFor();
await page.getByText(/Saved, revision \d+/).waitFor({ timeout: 20_000 });
await page.waitForTimeout(2500);

// 9. A third article, and the project page with the three.
const thirdId = await newArticle(secondId);
await (await brief(thirdId)).fill(demo.POINTERS_3);
await page.getByRole('radio', { name: /Short/ }).check();
await generated('A checklist for reading an eval run');
await page.goto(base);
await page.getByRole('heading', { name: 'Articles', level: 2 }).waitFor();
await page.getByText(/words/).first().waitFor();
await page.waitForTimeout(1500);
await shot('project', 640);

// 10. Model calls: the review of the first article, opened to its call.
await page.goto(`${base}/model-calls?article=${firstId}`);
await page.getByRole('heading', { name: 'Model calls', level: 1 }).waitFor();
await page.getByRole('table', { name: 'Model calls' }).getByRole('row').filter({ hasText: 'Review' }).getByRole('link', { name: 'Review' }).first().click();
await page.getByRole('heading', { name: 'Review', level: 1 }).waitFor();
await page.getByRole('link', { name: 'Call 1' }).click();
await page.getByRole('heading', { name: 'Call 1', level: 1 }).waitFor();
await page.waitForTimeout(800);
// Scrolled so that the facts of the call, its request and its response are in one window.
await page.getByText('Prompt template').evaluate((el) => window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 24));
await page.waitForTimeout(400);
await shot('model-calls');

await browser.close();
if (problems.length > 0) {
  console.log('Problems seen while shooting:');
  for (const problem of problems) console.log(`  ${problem}`);
  process.exit(1);
}
