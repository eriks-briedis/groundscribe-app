/**
 * Tables from sources, in a real browser against the real API and its worker: a writer loads a CSV file of five
 * columns, builds a table of three of them and some of its rows from the Sources screen, finds it again after a
 * reload with its line about where it is from, edits a cell and sees it marked as changed by hand once saved,
 * replaces the file with other values and is told the table is out of date, brings it up to date after being
 * told that the hand edit is replaced, and exports the article with the table in it as a pipe table.
 */
import { readFile } from 'node:fs/promises';

import { expect, test, type Page } from '@playwright/test';

import { article, saveStatus, signedIn } from './helpers';

const RESULTS = [
  'suite,passed,failed,seconds,notes',
  'retrieval-v1,5,5,41.5,baseline',
  'retrieval-v2,6,4,38.0,reranker off',
  'retrieval-v3,10,0,52.25,fixed',
  'retrieval-v4,8,2,9.5,flaky',
  '',
].join('\n');

// Row 2 passes one more test, and row 4 has a new note; nothing else is different.
const RESULTS_CHANGED = RESULTS.replace('retrieval-v2,6,4', 'retrieval-v2,7,3').replace('flaky', 'rerun');

const csv = (content: string) => ({ name: 'results.csv', mimeType: 'text/csv', buffer: Buffer.from(content) });

/** The specs after this one expect no project, so the one this one made is removed again. */
async function cleanUp(page: Page, projectId: string | null) {
  await page.evaluate(async (project) => {
    const token = document.cookie.split('; ').find((cookie) => cookie.startsWith('groundscribe_csrf='))?.split('=')[1] ?? '';
    if (project) await fetch(`/api/projects/${project}`, { method: 'DELETE', headers: { 'X-CSRF-Token': decodeURIComponent(token) } });
  }, projectId);
}

test('a table is built from three columns and some rows of a CSV file, stays linked to it, is marked where it was edited, and is brought up to date when the file changes', async ({
  page,
}) => {
  await signedIn(page);
  const sourceList = page.getByRole('list', { name: 'Sources' });
  const row = (name: string) => sourceList.getByRole('listitem').filter({ has: page.getByRole('button', { name, exact: true }) });
  const viewer = page.getByLabel('Text of the selected source');
  const dialog = page.getByRole('dialog', { name: 'Table from a source' });
  const origin = page.getByRole('group', { name: 'Where this table is from' });
  const table = article(page).getByRole('table');
  let projectId: string | null = null;

  try {
    await test.step('a CSV file of five columns is uploaded and read', async () => {
      await page.getByRole('button', { name: 'New project' }).first().click();
      await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
      projectId = /\/projects\/([^/]+)\/articles\/([^/]+)\/editor$/.exec(page.url())?.[1] ?? null;
      await page.getByRole('navigation', { name: 'Project' }).getByRole('link', { name: 'Sources' }).click();
      await page.locator('.drop-zone input[type="file"]').setInputFiles(csv(RESULTS));

      await expect(row('results.csv')).toContainText('Ready, addressable by row', { timeout: 20_000 });
      await page.getByRole('button', { name: 'results.csv', exact: true }).click();
      await expect(viewer.getByText('A table of 4 rows.')).toBeVisible();
    });

    await test.step('three columns and three rows are chosen, and a heading is renamed, in the dialog with a preview', async () => {
      await viewer.getByRole('button', { name: 'Insert as table' }).click();
      await expect(dialog.getByText('The table has 4 rows and 5 columns.')).toBeVisible();
      await expect(dialog.getByRole('checkbox', { name: 'notes' })).toBeVisible();

      const { height } = page.viewportSize() ?? { height: 0 };
      const box = await dialog.boundingBox();
      expect(box?.y).toBeGreaterThanOrEqual(0);
      expect((box?.y ?? 0) + (box?.height ?? 0)).toBeLessThanOrEqual(height);
      await expect(dialog.getByRole('button', { name: 'Insert table' })).toBeInViewport();

      await dialog.getByRole('checkbox', { name: 'failed' }).uncheck();
      await dialog.getByRole('checkbox', { name: 'seconds' }).uncheck();
      await dialog.getByLabel('Heading for suite').fill('Suite');
      await dialog.getByRole('radio', { name: 'A range of rows' }).check();
      await dialog.getByLabel('From row').fill('2');
      await dialog.getByLabel('To row').fill('4');

      await expect(dialog.getByText('The table has 3 rows and 3 columns.')).toBeVisible();
      const preview = dialog.getByRole('region', { name: 'Preview of the table' });
      await expect(preview.getByRole('columnheader')).toHaveText(['Suite', 'passed', 'notes']);
      await expect(preview.getByRole('cell')).toHaveText(['retrieval-v2', '6', 'reranker off', 'retrieval-v3', '10', 'fixed', 'retrieval-v4', '8', 'flaky']);
    });

    await test.step('inserting it puts it at the end of the article and opens the editor at it, with where it is from under it', async () => {
      await dialog.getByRole('button', { name: 'Insert table' }).click();

      await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
      await expect(table.getByRole('columnheader')).toHaveText(['Suite', 'passed', 'notes']);
      await expect(table.getByRole('cell')).toHaveCount(9);
      await expect(origin).toContainText('From results.csv, rows 2 to 4.');
      await expect(origin.getByRole('link', { name: 'results.csv' })).toHaveAttribute('href', /\/sources\?source=.+&rev=1&at=2$/);
      await expect(article(page).locator('th[scope="col"]')).toHaveCount(3);
    });

    await test.step('after a reload the table and its line are still there, and the table is listed beside the article', async () => {
      await page.reload();

      await expect(table.getByRole('cell', { name: 'retrieval-v3' })).toBeVisible();
      await expect(origin).toContainText('From results.csv, rows 2 to 4.');
      await expect(origin).not.toContainText('The source has changed.');
      const listed = page.getByRole('region', { name: 'Tables from sources' });
      await expect(listed).toContainText('results.csv, rows 2 to 4');
      await expect(listed).toContainText('Current');
    });

    await test.step('a cell is edited, and once the article is saved it is marked as changed by hand and says what the source has', async () => {
      await table.getByRole('cell', { name: '10', exact: true }).click();
      await page.keyboard.press('End');
      await page.keyboard.type(' (rerun)');

      await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });
      const edited = article(page).locator('.table-cell--by-hand');
      await expect(edited).toHaveText('10 (rerun)');
      await expect(edited).toHaveAttribute('title', 'Changed by hand; the source says "10".');
    });

    await test.step('Tab moves between cells and Enter makes no second line in one', async () => {
      await table.getByRole('cell', { name: 'reranker off' }).click();
      await page.keyboard.press('Tab');
      await expect(article(page).locator('td', { hasText: 'retrieval-v3' })).toBeVisible();
      await page.keyboard.press('Enter');
      expect(await page.evaluate(() => window.getSelection()?.anchorNode?.parentElement?.closest('tr')?.rowIndex)).toBe(3);
      await expect(table.getByRole('row')).toHaveCount(4);
    });

    await test.step('the file is replaced with other values, and the table is told it is out of date', async () => {
      await page.getByRole('navigation', { name: 'Project' }).getByRole('link', { name: 'Sources' }).click();
      await row('results.csv').locator('input[type="file"]').setInputFiles(csv(RESULTS_CHANGED));
      await expect(viewer.getByRole('combobox', { name: 'Revision' })).toContainText('Revision 2 (current)', { timeout: 20_000 });
      await expect(row('results.csv')).toContainText('Ready, addressable by row', { timeout: 20_000 });
      await page.getByRole('link', { name: 'Open editor' }).click();

      await expect(origin).toContainText('The source has changed.');
      await expect(page.getByRole('region', { name: 'Tables from sources' })).toContainText('Out of date');
    });

    await test.step('Update from source asks first, says how many cells change and that the hand edit is replaced, and then changes them', async () => {
      await origin.getByRole('button', { name: 'Update from source' }).click();
      const confirm = page.getByRole('dialog', { name: 'Update this table from its source?' });
      await expect(confirm).toContainText('3 cells will change to what the source says now. 1 of them was edited by hand, and that edit is replaced.');
      await confirm.getByRole('button', { name: 'Update table' }).click();

      await expect(table.getByRole('cell')).toHaveText(['retrieval-v2', '7', 'reranker off', 'retrieval-v3', '10', 'fixed', 'retrieval-v4', '8', 'rerun']);
      await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });
      await expect(origin).not.toContainText('The source has changed.', { timeout: 15_000 });
      await expect(article(page).locator('.table-cell--by-hand')).toHaveCount(0);
      await expect(page.getByRole('region', { name: 'Tables from sources' })).toContainText('Current');
    });

    await test.step('on a phone the table scrolls inside its own box and the page does not', async () => {
      await page.setViewportSize({ width: 390, height: 844 });

      await expect(table).toBeVisible();
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
      await expect(article(page).locator('.table-box')).toHaveCSS('overflow-x', 'auto');
      await page.setViewportSize({ width: 1280, height: 720 });
    });

    await test.step('the export holds the table as a pipe table, without the link to the source', async () => {
      await page.getByRole('link', { name: 'Export' }).click();
      await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/export$/);

      const download = page.waitForEvent('download');
      await page.getByRole('button', { name: 'Download .md' }).click();
      const text = await readFile(await (await download).path(), 'utf-8');

      expect(text).toContain('| Suite | passed | notes |\n| --- | --- | --- |\n| retrieval-v2 | 7 | reranker off |\n| retrieval-v3 | 10 | fixed |\n| retrieval-v4 | 8 | rerun |');
      expect(text).not.toContain('results.csv');
    });
  } finally {
    await cleanUp(page, projectId);
  }
});
