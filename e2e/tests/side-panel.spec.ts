/**
 * The side panel on the right folded into a thin rail, in a real browser against the real API: the choice is kept
 * across a reload, the sheet stays in the middle of the work area, the comments get room beside the text when the
 * panel is folded, and a button of the rail opens the panel on its tab with the keyboard on it.
 *
 * No model is needed.
 */
import { expect, test, type Page } from '@playwright/test';

import { article, saveStatus, signedIn } from './helpers';

test.use({ viewport: { width: 1440, height: 900 } });

/** The specs after this one expect no project, so what this one made is removed again. */
async function cleanUp(page: Page, projectId: string | null) {
  if (!projectId) return;
  await page.evaluate(async (project) => {
    const token = document.cookie.split('; ').find((cookie) => cookie.startsWith('groundscribe_csrf='))?.split('=')[1] ?? '';
    await fetch(`/api/projects/${project}`, { method: 'DELETE', headers: { 'X-CSRF-Token': decodeURIComponent(token) } });
  }, projectId);
}

/** How far the middle of the sheet is from the middle of the work area, in pixels. */
async function offCentre(page: Page) {
  const [sheet, canvas] = await Promise.all([page.locator('.editor__sheet').boundingBox(), page.locator('.editor__canvas').boundingBox()]);
  const middle = (box: typeof sheet) => (box?.x ?? 0) + (box?.width ?? 0) / 2;
  return Math.abs(middle(sheet) - middle(canvas));
}

test('the side panel folds into a rail that is remembered, frees room for the comments, and opens on a tab', async ({ page }) => {
  await signedIn(page);
  const margin = page.getByRole('region', { name: 'Comments beside the text' });
  const panel = page.getByRole('region', { name: 'Review' });
  let projectId: string | null = null;

  try {
    await test.step('a new project with some text, and both panels open', async () => {
      await page.getByRole('button', { name: 'New project' }).first().click();
      await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
      projectId = /\/projects\/([^/]+)\/articles\/([^/]+)\/editor$/.exec(page.url())?.[1] ?? null;
      await article(page).click();
      await page.keyboard.type('We moved the retrieval suite to the new index last week.');
      await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });

      await expect(panel.getByRole('tablist', { name: 'Side panel' })).toBeVisible();
      // Beside two panels the work area is too narrow for the comments to stand beside the text.
      await expect(margin).toHaveCount(0);
      expect(await offCentre(page)).toBeLessThan(2);
    });

    await test.step('folding keeps the keyboard on the button, gives the work area the room, and the sheet stays in the middle', async () => {
      const widthBefore = (await page.locator('.editor__canvas').boundingBox())?.width ?? 0;
      await page.getByRole('button', { name: 'Collapse evidence and comments' }).click();

      const expand = page.getByRole('button', { name: 'Expand evidence and comments' });
      await expect(expand).toBeFocused();
      await expect(expand).toHaveAttribute('aria-expanded', 'false');
      await expect(panel.getByRole('button', { name: 'Evidence', exact: true })).toBeVisible();
      await expect(panel.getByRole('button', { name: 'Comments', exact: true })).toBeVisible();
      expect((await panel.boundingBox())?.width).toBeCloseTo(44, 0);
      expect((await page.locator('.editor__canvas').boundingBox())?.width ?? 0).toBeGreaterThan(widthBefore);
      await expect(margin).toBeAttached();
      expect(await offCentre(page)).toBeLessThan(2);
    });

    await test.step('the choice is there after a reload, apart from the left panel', async () => {
      await page.reload();

      await expect(page.getByRole('button', { name: 'Expand evidence and comments' })).toBeVisible();
      await expect(page.getByRole('button', { name: 'Collapse claims and sources' })).toBeVisible();
      expect(await offCentre(page)).toBeLessThan(2);
    });

    await test.step('with both panels folded the sheet is still in the middle', async () => {
      await page.getByRole('button', { name: 'Collapse claims and sources' }).click();

      await expect(page.getByRole('button', { name: 'Expand claims and sources' })).toBeFocused();
      expect(await offCentre(page)).toBeLessThan(2);
      await page.getByRole('button', { name: 'Expand claims and sources' }).click();
    });

    await test.step('the Comments button opens the panel on the Comments tab, with the keyboard on it', async () => {
      await panel.getByRole('button', { name: 'Comments', exact: true }).click();

      const tab = panel.getByRole('tab', { name: /^Comments/ });
      await expect(tab).toHaveAttribute('aria-selected', 'true');
      await expect(tab).toBeFocused();
      await expect(margin).toHaveCount(0);
      expect(await offCentre(page)).toBeLessThan(2);

      await page.reload();
      await expect(page.getByRole('button', { name: 'Collapse evidence and comments' })).toBeVisible();
    });
  } finally {
    await cleanUp(page, projectId);
  }
});
