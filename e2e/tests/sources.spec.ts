/**
 * Sources: load files into a project, watch them being read, read them in the
 * viewer, replace one, and add more from the editor, in a real browser against
 * the real API and its worker.
 */
import { expect, test } from '@playwright/test';

import { signedIn } from './helpers';

const NOTES = [
  '## Run on the new index',
  '',
  'Suite: retrieval-v2. 6 of 10 tests passed.',
  'Failed: Q3, Q5, Q8, Q9. All four are multi-hop.',
  '',
  'Reranker was on for this run.',
  '',
].join('\n');

const NOTES_CHANGED = NOTES.replace('6 of 10 tests passed', '7 of 10 tests passed');

const RESULTS = ['suite,passed,total', 'retrieval-v2,6,10', 'retrieval-v1,7,10', ''].join('\n');

// The signature of a PNG file: enough for the file to be binary, and not text.
const PNG = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x00, 0x00, 0x00, 0x0d]);

const file = (name: string, content: string | Buffer, mimeType = 'text/plain') => ({
  name,
  mimeType,
  buffer: typeof content === 'string' ? Buffer.from(content) : content,
});

test('a writer loads files in one go, reads them, replaces one, and adds more from the editor', async ({ page }) => {
  await signedIn(page);
  const sourceList = page.getByRole('list', { name: 'Sources' });
  const row = (name: string) => sourceList.getByRole('listitem').filter({ has: page.getByRole('button', { name, exact: true }) });
  const viewer = page.getByLabel('Text of the selected source');

  await test.step('a project is started with the button and its Sources screen opened', async () => {
    await page.getByRole('button', { name: 'New project' }).first().click();
    await expect(page).toHaveURL(/\/projects\/[^/]+\/editor$/);
    await page.getByRole('navigation', { name: 'Project' }).getByRole('link', { name: 'Sources' }).click();

    await expect(page).toHaveURL(/\/projects\/[^/]+\/sources$/);
    await expect(page.getByRole('heading', { name: 'Sources', level: 1 })).toBeVisible();
    await expect(page.getByText('Drop files here')).toBeVisible();
  });

  await test.step('a Markdown file and a CSV file are uploaded together and both become ready', async () => {
    await page.locator('.drop-zone input[type="file"]').setInputFiles([
      file('eval-run-notes.md', NOTES, 'text/markdown'),
      file('retrieval-results.csv', RESULTS, 'text/csv'),
    ]);

    await expect(row('eval-run-notes.md')).toContainText('Ready, addressable by line', { timeout: 20_000 });
    await expect(row('retrieval-results.csv')).toContainText('Ready, addressable by row', { timeout: 20_000 });
  });

  await test.step('the Markdown file is read in the viewer with its line numbers', async () => {
    await page.getByRole('button', { name: 'eval-run-notes.md', exact: true }).click();

    await expect(viewer.getByText('Original text, revision 1.')).toBeVisible();
    await expect(viewer.getByText('3–4')).toBeVisible();
    await expect(viewer.getByText(/6 of 10 tests passed/)).toBeVisible();
    await expect(page).toHaveURL(/\?source=/);
  });

  await test.step('replacing the file keeps revision 1, offers revision 2 and marks what changed', async () => {
    await row('eval-run-notes.md')
      .locator('input[type="file"]')
      .setInputFiles(file('eval-run-notes.md', NOTES_CHANGED, 'text/markdown'));

    await expect(viewer.getByText(/7 of 10 tests passed/)).toBeVisible({ timeout: 20_000 });
    await expect(viewer.getByRole('combobox', { name: 'Revision' })).toContainText('Revision 2 (current)');
    await expect(viewer.getByRole('combobox', { name: 'Revision' })).toContainText('Revision 1');
    await expect(viewer.getByText('1 passage changed in this revision.')).toBeVisible();
    await expect(viewer.locator('.passage--changed')).toHaveCount(1);
    await expect(viewer.locator('.passage--changed')).toContainText('7 of 10 tests passed');
  });

  await test.step('a picture is kept but cannot be read', async () => {
    await page.locator('.drop-zone input[type="file"]').setInputFiles(file('whiteboard-photo.png', PNG, 'image/png'));

    await expect(row('whiteboard-photo.png')).toContainText('Not readable', { timeout: 20_000 });
    await expect(row('whiteboard-photo.png').getByRole('button', { name: 'Replace file for whiteboard-photo.png' })).toBeVisible();
    await expect(row('whiteboard-photo.png').getByRole('button', { name: /^Retry/ })).toHaveCount(0);

    await row('whiteboard-photo.png').getByRole('button', { name: 'More actions for whiteboard-photo.png' }).click();
    await expect(page.getByRole('menuitem', { name: 'Download original' })).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.getByRole('menu')).toHaveCount(0);
  });

  await test.step('pasted text becomes a source', async () => {
    await page.getByRole('button', { name: 'Paste text' }).click();
    const dialog = page.getByRole('dialog', { name: 'Paste text' });
    await dialog.getByLabel('Name').fill('Pasted notes');
    await dialog.getByLabel('Text').fill('Suite: retrieval-v2. 6 of 10 tests passed.');
    await dialog.getByRole('button', { name: 'Add' }).click();

    await expect(dialog).toHaveCount(0);
    await expect(row('Pasted notes')).toContainText('Ready, addressable by line', { timeout: 20_000 });
  });

  await test.step('the editor lists the sources in its rail', async () => {
    await page.getByRole('navigation', { name: 'Project' }).getByRole('link', { name: 'Editor' }).click();

    const rail = page.getByRole('complementary');
    await expect(rail.getByRole('link', { name: 'eval-run-notes.md' })).toBeVisible();
    await expect(rail.getByRole('link', { name: 'retrieval-results.csv' })).toBeVisible();
    await expect(rail.getByRole('link', { name: 'whiteboard-photo.png' })).toBeVisible();
    await expect(rail.getByRole('link', { name: 'Pasted notes' })).toBeVisible();
  });

  await test.step('one more file is added from the rail without leaving the editor', async () => {
    const rail = page.getByRole('complementary');
    await rail.locator('input[type="file"]').setInputFiles(file('extra-notes.md', '# Extra\n\nOne more note.\n', 'text/markdown'));

    await expect(rail.getByRole('link', { name: 'extra-notes.md' })).toBeVisible();
    await expect(rail.getByText('Added 1 file.')).toBeVisible();
    await expect(page).toHaveURL(/\/editor$/);
    await expect(page.getByRole('textbox', { name: 'Article' })).toBeVisible();
  });

  await test.step('a source is removed after asking', async () => {
    await page.getByRole('complementary').getByRole('link', { name: 'whiteboard-photo.png' }).click();
    await expect(page).toHaveURL(/\/sources\?source=/);

    await page.getByRole('button', { name: 'More actions for whiteboard-photo.png' }).click();
    await page.getByRole('menuitem', { name: 'Remove' }).click();
    const dialog = page.getByRole('dialog', { name: 'Remove this source?' });
    await expect(dialog).toContainText('The article is not changed.');
    await expect(dialog).toContainText('the claims that relied on it will need checking again');
    await dialog.getByRole('button', { name: 'Remove source' }).click();

    await expect(page.getByRole('button', { name: 'whiteboard-photo.png', exact: true })).toHaveCount(0);
    await expect(row('eval-run-notes.md')).toBeVisible();
  });

  await test.step('a source becomes an existing draft after asking, and is a source again without asking', async () => {
    await page.getByRole('button', { name: 'More actions for eval-run-notes.md' }).click();
    await page.getByRole('menuitem', { name: 'Use as existing draft' }).click();
    const dialog = page.getByRole('dialog', { name: 'Use as an existing draft?' });
    await dialog.getByRole('button', { name: 'Use as draft' }).click();
    await expect(row('eval-run-notes.md')).toContainText('Existing draft. Not used as evidence.');

    await page.getByRole('button', { name: 'More actions for eval-run-notes.md' }).click();
    await page.getByRole('menuitem', { name: 'Use as source instead' }).click();
    await expect(row('eval-run-notes.md')).toContainText('Source');
    await expect(page.getByRole('dialog')).toHaveCount(0);
  });
});
