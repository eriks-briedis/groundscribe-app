/**
 * The header of the editor at the narrowest wide window: with a long project name and a long article title it
 * stays one row, the names are cut and say what they are in full, and the actions keep their size.
 */
import { expect, test } from '@playwright/test';

import { signedIn } from './helpers';

const PROJECT = 'Retrieval evaluation notes for Q1 RAG';
const TITLE = 'Notes on a failed retrieval eval: what the headline pass rate hid';

test('the editor header stays on one row when the project and article names are long', async ({ page }) => {
  await signedIn(page);
  let projectId: string | null = null;

  try {
    await page.getByRole('button', { name: 'New project' }).first().click();
    await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
    const [, project = null, articleId = null] = /\/projects\/([^/]+)\/articles\/([^/]+)\/editor$/.exec(page.url()) ?? [];
    projectId = project;

    await page.evaluate(
      async ([projectToName, articleToName, projectName, articleTitle]) => {
        const token = document.cookie.split('; ').find((cookie) => cookie.startsWith('groundscribe_csrf='))?.split('=')[1] ?? '';
        const headers = { 'X-CSRF-Token': decodeURIComponent(token), 'Content-Type': 'application/json' };
        await fetch(`/api/projects/${projectToName}`, { method: 'PATCH', headers, body: JSON.stringify({ title: projectName }) });
        await fetch(`/api/projects/${projectToName}/articles/${articleToName}`, { method: 'PATCH', headers, body: JSON.stringify({ title: articleTitle }) });
      },
      [project, articleId, PROJECT, TITLE],
    );
    await page.reload();

    const header = page.getByRole('banner');
    for (const width of [1440, 1280]) {
      await page.setViewportSize({ width, height: 900 });
      await expect(header.getByRole('link', { name: PROJECT })).toHaveAttribute('title', PROJECT);
      await expect(header.getByRole('button', { name: TITLE, exact: true })).toBeVisible();
      const box = await header.boundingBox();
      expect(box?.height, `header height at ${width} px`).toBeLessThan(64);
      for (const name of ['Draft', 'Review article', 'Export']) {
        const action = header.getByRole(name === 'Export' || name === 'Draft' ? 'link' : 'button', { name, exact: true });
        const actionBox = await action.boundingBox();
        expect(actionBox?.height, `${name} at ${width} px`).toBeLessThan(48);
        await expect(action).toBeInViewport({ ratio: 1 });
      }
    }
  } finally {
    await page.evaluate(async (id) => {
      const token = document.cookie.split('; ').find((cookie) => cookie.startsWith('groundscribe_csrf='))?.split('=')[1] ?? '';
      if (id) await fetch(`/api/projects/${id}`, { method: 'DELETE', headers: { 'X-CSRF-Token': decodeURIComponent(token) } });
    }, projectId);
  }
});
