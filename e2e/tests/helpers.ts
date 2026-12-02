/** What the specs that write share: signing in, and the places in the editor they look at. */
import { expect, type Page, type Response } from '@playwright/test';

export const ADMIN_PASSWORD = 'first administrator passphrase';

export const isSave = (response: Response) =>
  response.request().method() === 'PUT' && /\/projects\/[^/]+\/articles\/[^/]+\/document$/.test(response.url());

export const isCheckpoint = (response: Response) => isSave(response) && response.request().postDataJSON().checkpoint === true;

export const article = (page: Page) => page.getByRole('textbox', { name: 'Article' });
export const saveStatus = (page: Page) => page.locator('[aria-live="polite"]');

/** The first test of a run sets the server up; a later spec in the same run finds an account and signs in. */
export async function signedIn(page: Page) {
  await page.goto('/');
  await expect(page).toHaveURL(/\/(setup|sign-in)$/);
  if (page.url().endsWith('/setup')) {
    await page.getByLabel('Display name').fill('Admin');
    await page.getByLabel('Sign-in name').fill('admin');
    await page.getByLabel('Password', { exact: true }).fill(ADMIN_PASSWORD);
    await page.getByLabel('Repeat password', { exact: true }).fill(ADMIN_PASSWORD);
    await page.getByLabel('Repeat password', { exact: true }).press('Enter');
  } else {
    await page.getByLabel('Sign-in name').fill('admin');
    await page.getByLabel('Password', { exact: true }).fill(ADMIN_PASSWORD);
    await page.getByLabel('Password', { exact: true }).press('Enter');
  }
  await expect(page).toHaveURL(/\/projects$/);
}
