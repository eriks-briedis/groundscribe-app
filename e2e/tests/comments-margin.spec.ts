/**
 * Comments beside the text, in a real browser against the real API, on a wide window: selecting text brings up a
 * small button beside it, which opens a box to write the comment in at the same place; each comment then stands in a
 * column to the right of the sheet, level with its text, and the column, the panel and the article agree on which
 * comment is selected. On a window too narrow for the column the comments are only in the panel.
 *
 * No model is needed: nothing here asks for an edit.
 */
import { expect, test, type Page } from '@playwright/test';

import { article, saveStatus, signedIn } from './helpers';

const FIRST = 'We moved the retrieval suite to the new index last week.';
const SECOND = 'The old index was quick.';
const PARAGRAPHS = [`${FIRST} Then we compared the pass rates.`, `${SECOND} I kept going without checking much.`];

test.use({ viewport: { width: 1680, height: 1000 } });

/** The specs after this one expect no project, so what this one made is removed again. */
async function cleanUp(page: Page, projectId: string | null) {
  if (!projectId) return;
  await page.evaluate(async (project) => {
    const token = document.cookie.split('; ').find((cookie) => cookie.startsWith('groundscribe_csrf='))?.split('=')[1] ?? '';
    await fetch(`/api/projects/${project}`, { method: 'DELETE', headers: { 'X-CSRF-Token': decodeURIComponent(token) } });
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

test('a button beside the selection opens a box to comment in, and the comments stand beside their text', async ({ page }) => {
  await signedIn(page);
  const margin = page.getByRole('region', { name: 'Comments beside the text' });
  const card = (instruction: string) => margin.getByRole('listitem').filter({ hasText: instruction });
  const mark = (words: string) => article(page).locator('.comment-mark', { hasText: words }).first();
  let projectId: string | null = null;

  /** The card's top edge against the first line of its text: they are level, to a line's height. */
  async function expectLevel(instruction: string, words: string) {
    const [cardBox, markBox] = await Promise.all([card(instruction).boundingBox(), mark(words).boundingBox()]);
    expect(Math.abs((cardBox?.y ?? 0) - (markBox?.y ?? 1000))).toBeLessThan(24);
  }

  try {
    await test.step('two paragraphs are written in a new project', async () => {
      await page.getByRole('button', { name: 'New project' }).first().click();
      await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
      projectId = /\/projects\/([^/]+)\/articles\/([^/]+)\/editor$/.exec(page.url())?.[1] ?? null;
      await article(page).click();
      await page.keyboard.type(PARAGRAPHS[0] ?? '');
      await page.keyboard.press('Enter');
      await page.keyboard.type(PARAGRAPHS[1] ?? '');
      await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });
      // With no comment yet the column takes no room.
      await expect(margin).toBeAttached();
    });

    await test.step('with no comment, the sheet is in the middle of the work area', async () => {
      const [sheetBox, canvasBox] = await Promise.all([page.locator('.editor__sheet').boundingBox(), page.locator('.editor__canvas').boundingBox()]);
      const middle = (box: typeof sheetBox) => (box?.x ?? 0) + (box?.width ?? 0) / 2;
      expect(Math.abs(middle(sheetBox) - middle(canvasBox))).toBeLessThan(2);
    });

    await test.step('selecting text brings up a button beside it, and clearing the selection takes it away', async () => {
      await expect(margin.getByRole('button', { name: 'Comment on selection' })).toHaveCount(0);

      await select(page, FIRST);
      const button = margin.getByRole('button', { name: 'Comment on selection' });
      await expect(button).toBeVisible();
      // Beside the sheet, level with the first line of the selection, and the article keeps the focus.
      const [buttonBox, sheetBox, lineBox] = await Promise.all([button.boundingBox(), page.locator('.editor__sheet').boundingBox(), article(page).locator('p').first().boundingBox()]);
      expect(buttonBox?.x ?? 0).toBeGreaterThan((sheetBox?.x ?? 0) + (sheetBox?.width ?? 0));
      expect(Math.abs((buttonBox?.y ?? 0) - (lineBox?.y ?? 1000))).toBeLessThan(24);
      await expect(article(page)).toBeFocused();

      await page.keyboard.press('ArrowRight');
      await expect(button).toHaveCount(0);
    });

    await test.step('the button opens a box at the selection, with the text area focused and the text still marked', async () => {
      await select(page, FIRST);
      await margin.getByRole('button', { name: 'Comment on selection' }).click();

      const box = margin.getByRole('form', { name: 'New comment' });
      await expect(box.getByRole('textbox', { name: 'New comment on the selection' })).toBeFocused();
      await expect(box.getByRole('button', { name: 'Add comment' })).toBeVisible();
      await expect(box.getByRole('button', { name: 'Cancel' })).toBeVisible();
      await expect(article(page).locator('.selection-mark')).toHaveText(FIRST);
    });

    await test.step('Escape gives the comment up, and the focus and the selection are back in the article', async () => {
      await page.keyboard.type('Never mind.');
      await page.keyboard.press('Escape');

      await expect(margin.getByRole('form', { name: 'New comment' })).toHaveCount(0);
      await expect(article(page)).toBeFocused();
      expect(await page.evaluate(() => window.getSelection()?.toString())).toBe(FIRST);
    });

    await test.step('Ctrl and Enter adds the comment, which stands beside its text', async () => {
      await margin.getByRole('button', { name: 'Comment on selection' }).click();
      await page.keyboard.type('Lead with what went wrong.');
      await page.keyboard.press('Control+Enter');

      await expect(card('Lead with what went wrong.')).toBeVisible();
      await expect(card('Lead with what went wrong.')).toContainText('Pending');
      await expect(mark(FIRST)).toBeVisible();
      await expectLevel('Lead with what went wrong.', FIRST);
      await expect(page.getByRole('tab', { name: /^Comments/ })).toHaveText('Comments · 1');
    });

    await test.step('with a comment beside it, the sheet is still in the middle of the work area', async () => {
      await page.getByRole('button', { name: 'Collapse evidence and comments' }).click();
      const [sheetBox, canvasBox] = await Promise.all([page.locator('.editor__sheet').boundingBox(), page.locator('.editor__canvas').boundingBox()]);
      const middle = (box: typeof sheetBox) => (box?.x ?? 0) + (box?.width ?? 0) / 2;
      expect(Math.abs(middle(sheetBox) - middle(canvasBox))).toBeLessThan(2);
      await expect(card('Lead with what went wrong.')).toBeVisible();
      await page.getByRole('button', { name: 'Expand evidence and comments' }).click();
    });

    await test.step('a second comment is added from the toolbar, and its card is below the first, level with its text', async () => {
      await select(page, SECOND);
      await page.getByRole('toolbar', { name: 'Formatting' }).getByRole('button', { name: 'Comment on selection' }).click();
      await expect(margin.getByRole('form', { name: 'New comment' })).toBeVisible();
      await page.keyboard.type('Say why it was quick.');
      await page.keyboard.press('Control+Enter');

      await expect(card('Say why it was quick.')).toBeVisible();
      await expectLevel('Say why it was quick.', SECOND);
      const [first, second] = await Promise.all([card('Lead with what went wrong.').boundingBox(), card('Say why it was quick.').boundingBox()]);
      expect((second?.y ?? 0)).toBeGreaterThan((first?.y ?? 0) + (first?.height ?? 0));
    });

    await test.step('choosing a card marks its text, and the panel agrees', async () => {
      await card('Say why it was quick.').getByRole('button', { name: /Say why it was quick/ }).click();

      await expect(card('Say why it was quick.')).toHaveAttribute('aria-current', 'true');
      await expect(article(page).locator('.comment-mark--selected')).toHaveText(SECOND);
      await expect(card('Say why it was quick.').getByRole('button', { name: 'Fix this' })).toBeVisible();
      await expect(card('Lead with what went wrong.').getByRole('button', { name: 'Fix this' })).toHaveCount(0);
      await expectLevel('Say why it was quick.', SECOND);

      await page.getByRole('tab', { name: /^Comments/ }).click();
      const inPanel = page.getByRole('region', { name: 'Comments', exact: true }).getByRole('listitem').filter({ hasText: 'Say why it was quick.' });
      await expect(inPanel).toHaveAttribute('aria-current', 'true');
    });

    await test.step('clicking the other marked text chooses its card, and Alt and Enter moves the keyboard to it', async () => {
      await mark(FIRST).click();
      await expect(card('Lead with what went wrong.')).toHaveAttribute('aria-current', 'true');
      await expect(card('Say why it was quick.')).not.toHaveAttribute('aria-current', 'true');

      await mark(SECOND).click();
      await page.keyboard.press('Alt+Enter');
      await expect(card('Say why it was quick.').getByRole('button', { name: /Say why it was quick/ })).toBeFocused();
    });

    await test.step('a window too narrow for the column has the comments in the panel only', async () => {
      await page.setViewportSize({ width: 1100, height: 900 });

      await expect(margin).toHaveCount(0);
      await expect(page.getByRole('button', { name: 'Comments · 2' })).toBeVisible();
      await page.setViewportSize({ width: 1680, height: 1000 });
      await expect(margin).toBeVisible();
    });
  } finally {
    await cleanUp(page, projectId);
  }
});
