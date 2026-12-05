/**
 * The editor fills the screen and the page itself does not scroll: a long article scrolls inside its canvas,
 * and nothing in a column that scrolls makes the page taller than the screen.
 */
import { expect, test } from '@playwright/test';

import { article, saveStatus, signedIn } from './helpers';

test.use({ viewport: { width: 1440, height: 900 } });

/** How far the page can be scrolled, and what reaches below the screen, for the message of a failure. */
const pageOverflow = () => {
  const root = document.scrollingElement ?? document.documentElement;
  const below = [...document.querySelectorAll<HTMLElement>('body *')]
    .filter((element) => getComputedStyle(element).position === 'absolute' && element.getBoundingClientRect().bottom + window.scrollY > window.innerHeight + 1)
    .map((element) => `${element.tagName.toLowerCase()}.${element.className}`);
  return { extra: root.scrollHeight - root.clientHeight, below: [...new Set(below)].slice(0, 8) };
};

test('a long article scrolls in its canvas and the page stays as tall as the screen', async ({ page }) => {
  await signedIn(page);
  let projectId: string | null = null;

  try {
    await page.getByRole('button', { name: 'New project' }).first().click();
    await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
    projectId = /\/projects\/([^/]+)\/articles\//.exec(page.url())?.[1] ?? null;

    await article(page).click();
    await page.keyboard.insertText('A long article');
    for (let line = 0; line < 80; line += 1) {
      await page.keyboard.press('Enter');
      await page.keyboard.insertText(`Paragraph ${line} of an article longer than the screen.`);
    }
    await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });

    const canvas = page.locator('.editor__canvas');
    expect(await canvas.evaluate((element) => element.scrollHeight > element.clientHeight), 'the canvas scrolls').toBe(true);

    for (const top of [0, 100_000]) {
      await canvas.evaluate((element, to) => element.scrollTo(0, to), top);
      const { extra, below } = await page.evaluate(pageOverflow);
      expect(extra, `the page scrolls with the canvas at ${top}; below the screen: ${below.join(', ')}`).toBe(0);
    }

    // More comments than the side panel is tall.
    const box = page.getByRole('form', { name: 'New comment' });
    for (let line = 0; line < 14; line += 1) {
      await page.getByText(`Paragraph ${line} of an article`, { exact: false }).click({ clickCount: 3 });
      await page.getByRole('toolbar', { name: 'Formatting' }).getByRole('button', { name: 'Comment on selection' }).click();
      await box.getByRole('textbox', { name: 'New comment on the selection' }).fill(`Comment ${line} on a paragraph.`);
      await box.getByRole('button', { name: 'Add comment' }).click();
      await expect(page.getByRole('tab', { name: `Comments · ${line + 1}` })).toBeVisible();
    }
    await page.getByRole('tab', { name: /^Comments/ }).click();
    const list = page.locator('.comments-panel__body');
    expect(await list.evaluate((element) => element.scrollHeight > element.clientHeight), 'the comments scroll').toBe(true);
    const { extra, below } = await page.evaluate(pageOverflow);
    expect(extra, `the page scrolls with the comments; below the screen: ${below.join(', ')}`).toBe(0);
  } finally {
    if (projectId) {
      await page.evaluate(async (project) => {
        const token = document.cookie.split('; ').find((cookie) => cookie.startsWith('groundscribe_csrf='))?.split('=')[1] ?? '';
        await fetch(`/api/projects/${project}`, { method: 'DELETE', headers: { 'X-CSRF-Token': decodeURIComponent(token) } });
      }, projectId);
    }
  }
});
