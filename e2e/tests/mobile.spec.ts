/**
 * The editor on a phone, in a real browser against the real API and its worker: one compact header with a
 * More menu, no sideways scrolling, the sources and the comments reached from the menu, typing in the
 * article, and the bar that asks for a check once a checked sentence has been edited.
 *
 * It uses the same small fake model as the claims spec for the check.
 */
import type { Server } from 'node:http';

import { expect, test, type Page } from '@playwright/test';

import { startFakeModelEndpoint } from './fakeModelEndpoint';
import { article, saveStatus, signedIn } from './helpers';

const PORT = 8071;
const NOTES = ['## Run on the new index', '', 'Suite: retrieval-v2. 6 of 10 tests passed.', '', 'Reranker was on for this run.', ''].join('\n');
const TEXT = 'We moved the suite last week. 6 of 10 tests passed. I read that as a decent first result.';

test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
// Two checks, a source read in the background and a model to test: more than the usual half minute.
test.setTimeout(120_000);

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

/** Runs `action` on a page whose scripts take `rate` times as long as usual, as they do on a slow machine. */
async function onSlowMachine(page: Page, rate: number, action: () => Promise<void>) {
  const session = await page.context().newCDPSession(page);
  await session.send('Emulation.setCPUThrottlingRate', { rate });
  try {
    await action();
  } finally {
    await session.send('Emulation.setCPUThrottlingRate', { rate: 1 });
  }
}

/** The page is as wide as the phone: nothing makes it scroll sideways. */
async function expectNoSidewaysScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBe(0);
}

const more = (page: Page) => page.getByRole('button', { name: 'More', exact: true });

async function choose(page: Page, item: string | RegExp) {
  await more(page).tap();
  await page.getByRole('menuitem', typeof item === 'string' ? { name: item, exact: true } : { name: item }).tap();
}

test('on a phone, the menu leads everywhere, the article can be written, and an edit to a checked sentence asks for a check', async ({ page }) => {
  await signedIn(page);
  const bar = page.getByRole('group', { name: 'Claims waiting for a check' });
  const passed = (state: string) => article(page).locator(`.claim--${state}`, { hasText: /\d of 10 tests passed/ });
  let projectId: string | null = null;

  try {
    await test.step('Projects has one compact header and does not scroll sideways', async () => {
      await expect(page.getByRole('heading', { name: 'Projects', level: 1 })).toBeVisible();
      await expectNoSidewaysScroll(page);
      const header = await page.getByRole('banner').boundingBox();
      expect(header?.height).toBeLessThanOrEqual(48);
    });

    await test.step('a model connection is saved from Settings, which the menu leads to', async () => {
      await choose(page, 'Settings');
      await expect(page).toHaveURL(/\/settings\/model$/);
      await expectNoSidewaysScroll(page);
      await page.getByLabel('Base URL').fill(`http://127.0.0.1:${PORT}/v1`);
      await page.getByLabel(/^API key/).fill('sk-test-1234');
      await page.getByLabel('Model identifier').fill('example-model');
      await page.getByRole('button', { name: 'Test connection' }).click();
      await expect(page.getByText('This connection works.')).toBeVisible({ timeout: 60_000 });
      await page.getByRole('button', { name: 'Save', exact: true }).click();
      await expect(page.getByText('Saved.')).toBeVisible();
    });

    await test.step('a project is started, and its header is one row of at most 48 pixels', async () => {
      await choose(page, 'Projects');
      await page.getByRole('button', { name: 'New project' }).first().click();
      await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
      projectId = /\/projects\/([^/]+)\/articles\/([^/]+)\/editor$/.exec(page.url())?.[1] ?? null;
      await expect(article(page)).toBeVisible();
      await expectNoSidewaysScroll(page);
      const header = await page.getByRole('banner').boundingBox();
      expect(header?.height).toBeLessThanOrEqual(48);
    });

    await test.step('the menu marks the editor, and leads to Sources, the project page and back', async () => {
      await more(page).tap();
      await expect(page.getByRole('menuitem', { name: 'Editor', exact: true })).toHaveAttribute('aria-current', 'page');
      await page.getByRole('menuitem', { name: 'Sources', exact: true }).tap();
      await expect(page).toHaveURL(/\/projects\/[^/]+\/sources$/);
      await expect(page.getByRole('heading', { name: 'Sources', level: 1 })).toBeVisible();
      await expectNoSidewaysScroll(page);

      await choose(page, 'Articles');
      await expect(page).toHaveURL(/\/projects\/[^/]+$/);
      await expect(page.getByRole('heading', { name: 'Articles', level: 2 })).toBeVisible();
      await expectNoSidewaysScroll(page);
      await page.getByRole('list', { name: 'Articles' }).getByRole('link').first().tap();
      await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
      await expect(article(page)).toBeVisible();
    });

    await test.step('Add sources in the menu opens the file picker', async () => {
      await more(page).tap();
      const chooser = page.waitForEvent('filechooser');
      await page.getByRole('menuitem', { name: 'Add sources', exact: true }).tap();
      await (await chooser).setFiles({ name: 'eval-run-notes.md', mimeType: 'text/markdown', buffer: Buffer.from(NOTES) });

      await choose(page, 'Claims and sources');
      const sheet = page.getByRole('dialog', { name: 'Claims and sources' });
      await expect(sheet.getByRole('link', { name: 'eval-run-notes.md' })).toBeVisible();
      await expect(sheet.getByText('No sources yet. Add a source to check claims.')).toHaveCount(0, { timeout: 30_000 });
      await sheet.getByRole('button', { name: 'Close' }).tap();
      await expect(more(page)).toBeFocused();
    });

    await test.step('Read on the Sources page brings the text, which sits under the list, into view', async () => {
      await choose(page, 'Sources');
      const viewer = page.getByRole('complementary', { name: 'Text of the selected source' });
      await expect(viewer).not.toBeInViewport();
      await page.getByRole('button', { name: 'Read eval-run-notes.md' }).tap();
      await expect(viewer).toBeInViewport();
      await expect(viewer).toBeFocused();

      await viewer.getByRole('button', { name: 'Back to the list' }).tap();
      await expect(page.getByRole('heading', { name: 'Sources', level: 1 })).toBeInViewport();
      await expectNoSidewaysScroll(page);
      await choose(page, 'Articles');
      await page.getByRole('list', { name: 'Articles' }).getByRole('link').first().tap();
      await expect(article(page)).toBeVisible();
    });

    await test.step('the article is written in the editor, under the toolbar that scrolls sideways', async () => {
      await expect(page.getByRole('toolbar', { name: 'Formatting' }).getByRole('button', { name: 'Undo' })).toBeVisible();
      await article(page).click();
      await page.keyboard.type(TEXT);

      await expect(article(page)).toContainText(TEXT);
      await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });
      await expectNoSidewaysScroll(page);
    });

    await test.step('a check from the sheet links the sentence to the source', async () => {
      await choose(page, 'Claims and sources');
      await page.getByRole('dialog', { name: 'Claims and sources' }).getByRole('button', { name: 'Check now' }).tap();
      await expect(passed('evidence')).toHaveText('6 of 10 tests passed', { timeout: 60_000 });
      await page.getByRole('dialog', { name: 'Claims and sources' }).getByRole('button', { name: 'Close' }).tap();
    });

    await test.step('editing the checked sentence brings up the bar, which asks for a recheck', async () => {
      await expect(bar).toHaveCount(0);
      // The sentence wraps on a phone, so its box has gaps: the first word is found in its first line.
      const first = await passed('evidence').evaluate((element) => {
        const { x, y } = element.getClientRects()[0] ?? element.getBoundingClientRect();
        return { x, y };
      });
      // The first tap of the double-click opens the evidence sheet and the second one closes it, which gives the
      // article the focus back. On a slow machine the word is selected before that happens, and the article must
      // not put the caret from before the double-click in its place.
      await onSlowMachine(page, 20, async () => {
        await page.mouse.dblclick(first.x + 3, first.y + 8);
        await page.keyboard.type('9');
      });

      await expect(article(page)).toContainText('9 of 10 tests passed');
      await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });
      await expect(bar).toContainText('1 claim needs rechecking.', { timeout: 15_000 });
      await expectNoSidewaysScroll(page);
    });

    await test.step('Check now in the bar rechecks it, says how it ended, and goes', async () => {
      await bar.getByRole('button', { name: 'Check now' }).tap();

      await expect(bar).toContainText('Checked. 1 contradicted.', { timeout: 60_000 });
      await expect(bar).toHaveCount(0, { timeout: 15_000 });
      await expect(passed('contradicted')).toHaveText('9 of 10 tests passed');
    });

    await test.step('the comments are reached from the menu, as a sheet with a Close button', async () => {
      await choose(page, /^Comments/);
      const sheet = page.getByRole('dialog', { name: 'Comments' });
      await expect(sheet).toBeVisible();
      await expectNoSidewaysScroll(page);
      await sheet.getByRole('button', { name: 'Close' }).tap();
      await expect(sheet).toHaveCount(0);
      await expect(more(page)).toBeFocused();
    });
  } finally {
    await cleanUp(page, projectId);
  }
});
