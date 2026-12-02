/**
 * Version history and export, in a real browser against the real API: two kept
 * versions of an article, the older one compared with the current one, named
 * and restored, and the result exported as a Markdown file.
 */
import { readFile } from 'node:fs/promises';

import { expect, test } from '@playwright/test';

import { article, isCheckpoint, saveStatus, signedIn } from './helpers';

const TITLE = 'Notes on a failed retrieval eval';
const FILE_NAME = 'notes-on-a-failed-retrieval-eval.md';
const FIRST = 'Overlap helps multi-hop questions.';
const SECOND = 'Overlap hurts latency, so we dropped it.';

test('a writer compares an older version with the current one, names and restores it, and exports the article', async ({
  page,
}) => {
  await signedIn(page);

  await test.step('a heading and a paragraph are kept as a version with Ctrl+S', async () => {
    await page.getByRole('button', { name: 'New project' }).first().click();
    await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
    await article(page).click();
    await page.keyboard.type(`# ${TITLE}`);
    await page.keyboard.press('Enter');
    await page.keyboard.type(FIRST);

    const kept = page.waitForResponse(isCheckpoint);
    await page.keyboard.press('Control+S');

    expect((await kept).ok()).toBe(true);
    await expect(saveStatus(page)).toContainText('Saved, revision');
    await expect(page.getByRole('button', { name: TITLE, exact: true })).toBeVisible();
    await expect(page).toHaveTitle(`${TITLE} · GroundScribe`);
  });

  await test.step('the paragraph is changed and kept as the next version', async () => {
    await page.keyboard.press('Control+End');
    await page.keyboard.press('Shift+Home');
    await page.keyboard.type(SECOND);

    const kept = page.waitForResponse(isCheckpoint);
    await page.keyboard.press('Control+S');

    expect((await kept).ok()).toBe(true);
    await expect(article(page)).toContainText(SECOND);
  });

  await test.step('Versions lists the saves, newest first, and compares an earlier one with the current', async () => {
    await page.getByRole('link', { name: 'Versions' }).click();

    await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/versions$/);
    await expect(page).toHaveTitle(`${TITLE} — versions · GroundScribe`);
    const saves = page.getByRole('button', { name: /Saved by you/ });
    await expect(saves.first()).toContainText('· current');
    await saves.nth(1).click();

    await expect(page).toHaveURL(/\/versions\?rev=\d+$/);
    const main = page.getByRole('main');
    await expect(main.locator('del').first()).toContainText('helps');
    await expect(main.locator('ins').first()).toContainText('hurts');
    await expect(main).toContainText('Struck text is in revision');
  });

  await test.step('the version is given a name', async () => {
    await page.getByRole('button', { name: 'Name this version' }).click();
    await page.getByRole('textbox', { name: 'Version name' }).fill('First draft');
    await page.getByRole('textbox', { name: 'Version name' }).press('Enter');

    await expect(page.getByRole('button', { name: 'Rename' })).toBeVisible();
    await expect(page.getByRole('button', { name: /Saved by you/ }).nth(1)).toContainText('First draft');
  });

  await test.step('restoring it asks first, then lands in the editor with the old text back', async () => {
    await page.getByRole('button', { name: /^Restore revision/ }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Restore' }).click();

    await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
    await expect(article(page)).toContainText(FIRST);
    await expect(article(page)).not.toContainText(SECOND);
  });

  await test.step('the restore is a new version on top, and nothing was deleted', async () => {
    await page.getByRole('link', { name: 'Versions' }).click();

    await expect(page.getByRole('button', { name: /^rev \d+ Restored/ }).first()).toContainText('· current');
    await expect(page.getByRole('button', { name: /First draft/ })).toBeVisible();
  });

  await test.step('Export previews the Markdown file', async () => {
    await page.getByRole('link', { name: 'Back to editor' }).click();
    await page.getByRole('link', { name: 'Export' }).click();

    await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/export$/);
    await expect(page).toHaveTitle(`${TITLE} — export · GroundScribe`);
    const preview = page.getByRole('region', { name: `Contents of ${FILE_NAME}` });
    await expect(preview).toContainText(`# ${TITLE}`);
    await expect(preview).toContainText(FIRST);
  });

  await test.step('Download .md hands over a file named after the title, with the text in it', async () => {
    const download = page.waitForEvent('download');
    await page.getByRole('button', { name: 'Download .md' }).click();

    const file = await download;
    expect(file.suggestedFilename()).toBe(FILE_NAME);
    const text = await readFile(await file.path(), 'utf-8');
    expect(text).toContain(`# ${TITLE}`);
    expect(text).toContain(FIRST);
    expect(text).not.toContain(SECOND);
  });
});
