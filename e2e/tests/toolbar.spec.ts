/**
 * The toolbar of the editor at the narrowest widths that have a column beside the article: every control
 * lies inside the column of the article and none is covered, the button for a comment on a selection included.
 */
import { expect, test } from '@playwright/test';

import { article, signedIn } from './helpers';

test('every toolbar control is whole and reachable beside the rail and the evidence column', async ({ page }) => {
  await signedIn(page);
  let projectId: string | null = null;

  try {
    await page.getByRole('button', { name: 'New project' }).first().click();
    await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
    projectId = /\/projects\/([^/]+)\/articles\//.exec(page.url())?.[1] ?? null;

    await article(page).click();
    await page.keyboard.type('A sentence to select for a comment.');
    await page.keyboard.press('ControlOrMeta+A');

    const toolbar = page.getByRole('toolbar', { name: 'Formatting' });
    const comment = toolbar.getByRole('button', { name: 'Comment on selection' });
    for (const width of [1280, 1024]) {
      await page.setViewportSize({ width, height: 800 });
      await expect(comment).toBeEnabled();
      if (width >= 1280) await expect(page.getByRole('tab', { name: 'Evidence' })).toBeVisible();

      const bold = await toolbar.getByRole('button', { name: 'Bold' }).boundingBox();
      const commentBox = await comment.boundingBox();
      expect(commentBox?.y, `the comment button is on the row of the others at ${width} px`).toBeCloseTo(bold?.y ?? -1, 0);

      const column = await page.locator('.editor').boundingBox();
      expect(column, `editor column at ${width} px`).not.toBeNull();
      for (const control of await toolbar.getByRole('button').all()) {
        const name = (await control.getAttribute('aria-label')) ?? (await control.innerText()).trim();
        const box = await control.boundingBox();
        expect(box, `${name} at ${width} px`).not.toBeNull();
        if (!box || !column) continue;
        expect(box.x, `${name} starts inside the column at ${width} px`).toBeGreaterThanOrEqual(column.x);
        expect(box.x + box.width, `${name} ends inside the column at ${width} px`).toBeLessThanOrEqual(column.x + column.width);
        const covered = await control.evaluate((element) => {
          const { left, top, width: w, height } = element.getBoundingClientRect();
          const hit = document.elementFromPoint(left + w / 2, top + height / 2);
          return hit === null || !element.contains(hit);
        });
        expect(covered, `${name} is covered at ${width} px`).toBe(false);
      }
    }
  } finally {
    await page.evaluate(async (id) => {
      const token = document.cookie.split('; ').find((cookie) => cookie.startsWith('groundscribe_csrf='))?.split('=')[1] ?? '';
      if (id) await fetch(`/api/projects/${id}`, { method: 'DELETE', headers: { 'X-CSRF-Token': decodeURIComponent(token) } });
    }, projectId);
  }
});
