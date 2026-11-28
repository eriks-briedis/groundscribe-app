/**
 * Text that could not be saved is not lost: the writer's connection to the
 * server fails while they type, they leave the editor, and when they open the
 * article again the text is back and is saved by itself.
 */
import { expect, test } from '@playwright/test';

import { article, isSave, saveStatus, signedIn } from './helpers';

const FIRST = 'This paragraph reached the server.';
const SECOND = 'This paragraph was typed while saving failed.';
const BROUGHT_BACK = 'Changes that had not been saved were brought back from this browser.';

test('text typed while saving fails is brought back, saved, and kept after a reload', async ({ page }) => {
  await signedIn(page);

  await test.step('a paragraph is typed and saved', async () => {
    await page.getByRole('button', { name: 'New project' }).first().click();
    await expect(page).toHaveURL(/\/projects\/[^/]+\/editor$/);
    const saved = page.waitForResponse(isSave);
    await article(page).click();
    await page.keyboard.type(FIRST);

    expect((await saved).ok()).toBe(true);
    await expect(saveStatus(page)).toContainText('Saved, revision');
  });
  const editorUrl = page.url();

  await test.step('saving starts to fail, and a second paragraph is typed', async () => {
    await page.route('**/api/projects/*/document', (route) =>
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
    await page.unroute('**/api/projects/*/document');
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
