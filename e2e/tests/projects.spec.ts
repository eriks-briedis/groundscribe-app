/**
 * Writing: from the first click on New project to a deleted project, in a real
 * browser against the real API. Typing is saved by itself, Ctrl+S keeps a
 * version, and a second tab that saves first is told so instead of being
 * silently overwritten.
 */
import { expect, test } from '@playwright/test';

import { article, isCheckpoint, isSave, saveStatus, signedIn } from './helpers';

const TITLE = 'Chunk overlap, a first look';
const RENAMED = 'Chunk overlap project';

test('a writer starts a project in one click, writes, and is warned before a second tab overwrites them', async ({
  context,
}) => {
  const page = await context.newPage();
  await signedIn(page);

  await test.step('New project opens an empty article at once', async () => {
    await page.getByRole('button', { name: 'New project' }).first().click();

    await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
    await expect(article(page)).toBeVisible();
    await expect(saveStatus(page)).toContainText('Saved, revision');
    await expect(page.getByText('No sources yet. Drop files anywhere on this page.')).toBeVisible();
  });
  const editorUrl = page.url();

  await test.step('typing a heading and a paragraph is saved by itself', async () => {
    const saved = page.waitForResponse(isSave);
    await article(page).click();
    await page.keyboard.type(`# ${TITLE}`);
    await page.keyboard.press('Enter');
    await page.keyboard.type('Overlap helps multi-hop questions.');

    await expect(saveStatus(page)).toHaveText('Unsaved changes');
    expect((await saved).ok()).toBe(true);
    await expect(saveStatus(page)).toContainText('Saved, revision');
  });

  await test.step('after a reload the text is still there', async () => {
    await page.reload();

    await expect(article(page).getByRole('heading', { level: 1 })).toHaveText(TITLE);
    await expect(article(page)).toContainText('Overlap helps multi-hop questions.');
  });

  await test.step('Ctrl+S saves at once and keeps a version', async () => {
    const checkpoint = page.waitForResponse(isCheckpoint);
    await article(page).click();
    await page.keyboard.press('Control+S');

    expect((await checkpoint).ok()).toBe(true);
    await expect(saveStatus(page)).toContainText('Saved, revision');
  });

  const second = await context.newPage();
  await test.step('the same article in a second tab', async () => {
    await second.goto(editorUrl);
    await expect(article(second)).toContainText('Overlap helps multi-hop questions.');
  });

  await test.step('the first tab saves a change', async () => {
    const saved = page.waitForResponse(isSave);
    await article(page).click();
    await page.keyboard.press('Control+End');
    await page.keyboard.type(' First tab.');

    expect((await saved).ok()).toBe(true);
    await expect(saveStatus(page)).toContainText('Saved, revision');
  });

  await test.step('the second tab is told, and nothing is overwritten', async () => {
    await article(second).click();
    await second.keyboard.press('Control+End');
    await second.keyboard.type(' Second tab.');

    await expect(second.getByText('This article was changed somewhere else')).toBeVisible();
    await expect(second.getByText('Nothing was overwritten.')).toBeVisible();
    await expect(saveStatus(second)).toHaveText('Not saved: changed elsewhere');
  });

  await test.step('Keep mine saves the second tab\'s text', async () => {
    await second.getByRole('button', { name: 'Keep mine' }).click();

    await expect(saveStatus(second)).toContainText('Saved, revision');
    await expect(second.getByText('This article was changed somewhere else')).toHaveCount(0);
    await second.close();
  });

  await test.step('Projects lists the project under the heading of its first article, with its counts, and opening it shows its articles', async () => {
    await page.getByRole('link', { name: 'GroundScribe' }).click();

    await expect(page).toHaveURL(/\/projects$/);
    const row = page.getByRole('listitem').filter({ has: page.getByRole('link', { name: TITLE, exact: true }) });
    await expect(row).toContainText('1 article');
    await expect(row).toContainText('0 sources');
    await row.getByRole('link', { name: TITLE, exact: true }).click();

    await expect(page).toHaveURL(/\/projects\/[^/]+$/);
    const articles = page.getByRole('list', { name: 'Articles' });
    await expect(articles.getByRole('link', { name: TITLE, exact: true })).toBeVisible();
    await expect(articles).toContainText('words');
    await expect(articles).toContainText('changed');
  });

  await test.step('a project can be renamed, and its article keeps its title', async () => {
    await page.getByRole('link', { name: 'GroundScribe' }).click();
    await page.getByRole('button', { name: `Rename ${TITLE}` }).click();
    await page.getByRole('textbox', { name: `Name of ${TITLE}` }).fill(RENAMED);
    await page.getByRole('button', { name: 'Save' }).click();

    await expect(page.getByRole('link', { name: RENAMED, exact: true })).toBeVisible();
    await expect(page.getByRole('link', { name: TITLE, exact: true })).toHaveCount(0);
    await page.getByRole('link', { name: RENAMED, exact: true }).click();
    await expect(page.getByRole('list', { name: 'Articles' }).getByRole('link', { name: TITLE, exact: true })).toBeVisible();
    await page.getByRole('link', { name: 'GroundScribe' }).click();
  });

  await test.step('deleting asks first, then removes the project', async () => {
    await page.getByRole('button', { name: `Delete ${RENAMED}` }).click();
    const dialog = page.getByRole('dialog', { name: 'Delete this project?' });
    await expect(dialog).toContainText('This cannot be undone.');
    await dialog.getByRole('button', { name: 'Delete project' }).click();

    await expect(page.getByRole('link', { name: RENAMED, exact: true })).toHaveCount(0);
    await expect(page.getByRole('heading', { name: 'No projects yet' })).toBeVisible();
  });
});
