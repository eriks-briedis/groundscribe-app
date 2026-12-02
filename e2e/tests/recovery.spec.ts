/**
 * Text that could not be saved is not lost: the writer's connection to the
 * server fails while they type, they leave the editor, and when they open the
 * article again the text is back and is saved by itself.
 */
import { expect, test } from '@playwright/test';

import { article, isSave, saveStatus, signedIn } from './helpers';

const FIRST = 'This paragraph reached the server.';
const SECOND = 'This paragraph was typed while saving failed.';
const OTHER_PAGE = 'Typed in the other page.';
const THIS_PAGE = 'Typed in this page.';
const BROUGHT_BACK = 'Changes that had not been saved were brought back from this browser.';

test('text typed while saving fails is brought back, saved, and kept after a reload', async ({ page }) => {
  await signedIn(page);

  await test.step('a paragraph is typed and saved', async () => {
    await page.getByRole('button', { name: 'New project' }).first().click();
    await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
    const saved = page.waitForResponse(isSave);
    await article(page).click();
    await page.keyboard.type(FIRST);

    expect((await saved).ok()).toBe(true);
    await expect(saveStatus(page)).toContainText('Saved, revision');
  });
  const editorUrl = page.url();

  await test.step('saving starts to fail, and a second paragraph is typed', async () => {
    await page.route('**/api/projects/*/articles/*/document', (route) =>
      route.request().method() === 'PUT' ? route.abort() : route.continue(),
    );
    await page.keyboard.press('Enter');
    await page.keyboard.type(SECOND);

    await expect(saveStatus(page)).toHaveText('Not saved. Retrying…');
  });

  await test.step('the writer leaves the editor with the text unsaved', async () => {
    await page.getByRole('link', { name: 'GroundScribe' }).click();

    await expect(page).toHaveURL(/\/projects$/);
  });

  await test.step('the connection is back, and the article is opened again: the text is there', async () => {
    await page.unroute('**/api/projects/*/articles/*/document');
    const recovered = page.waitForResponse(isSave);
    await page.goto(editorUrl);

    await expect(article(page)).toContainText(FIRST);
    await expect(article(page)).toContainText(SECOND);
    await expect(page.getByText(BROUGHT_BACK)).toBeVisible();
    expect((await recovered).ok()).toBe(true);
    await expect(saveStatus(page)).toContainText('Saved, revision');
  });

  await test.step('after a reload the second paragraph is on the server, and nothing is brought back', async () => {
    await page.reload();

    await expect(article(page)).toContainText(SECOND);
    await expect(saveStatus(page)).toContainText('Saved, revision');
    await expect(page.getByText(BROUGHT_BACK)).toHaveCount(0);
  });
});

test('two pages on one article keep a safety copy each, and neither replaces the other', async ({ context }) => {
  const first = await context.newPage();
  await signedIn(first);
  await first.getByRole('button', { name: 'New project' }).first().click();
  await expect(first).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
  const saved = first.waitForResponse(isSave);
  await article(first).click();
  await first.keyboard.type(FIRST);
  expect((await saved).ok()).toBe(true);
  await expect(saveStatus(first)).toContainText('Saved, revision');
  const editorUrl = first.url();

  const second = await context.newPage();
  await second.goto(editorUrl);
  await expect(article(second)).toContainText(FIRST);

  await test.step('saving is blocked, and each page types something different', async () => {
    await context.route('**/api/projects/*/articles/*/document', (route) =>
      route.request().method() === 'PUT' ? route.abort() : route.continue(),
    );
    await article(second).click();
    await second.keyboard.press('Control+End');
    await second.keyboard.press('Enter');
    await second.keyboard.type(OTHER_PAGE);
    await expect(saveStatus(second)).toHaveText('Not saved. Retrying…');

    await article(first).click();
    await first.keyboard.press('Control+End');
    await first.keyboard.press('Enter');
    await first.keyboard.type(THIS_PAGE);
    await expect(saveStatus(first)).toHaveText('Not saved. Retrying…');
  });

  await test.step('after a reload the page has its own text back, and the other page\'s text is one click away', async () => {
    // The browser asks before leaving a page with unsaved text.
    first.once('dialog', (dialog) => void dialog.accept());
    await context.unroute('**/api/projects/*/articles/*/document');
    await first.reload();

    await expect(article(first)).toContainText(THIS_PAGE);
    await expect(article(first)).not.toContainText(OTHER_PAGE);
    await expect(first.getByText(BROUGHT_BACK)).toBeVisible();
    await expect(first.getByText('There is 1 older unsaved version in this browser as well.')).toBeVisible();

    await first.getByRole('button', { name: 'Show them' }).click();
    const dialog = first.getByRole('dialog', { name: 'Unsaved versions in this browser' });
    await expect(dialog.getByRole('listitem')).toHaveCount(1);
    await expect(dialog.getByRole('listitem')).toContainText(OTHER_PAGE);
  });
});
