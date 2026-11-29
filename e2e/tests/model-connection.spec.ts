/**
 * The model connection screen in a real browser against the real API: a
 * writer tests a connection to a small fake endpoint, saves it, finds it again
 * after a reload without its key, and removes it.
 */
import type { Server } from 'node:http';

import { expect, test } from '@playwright/test';

import { startFakeModelEndpoint } from './fakeModelEndpoint';
import { signedIn } from './helpers';

const PORT = 8071;
const KEY = 'sk-test-1234';

let endpoint: Server;

test.beforeAll(async () => {
  endpoint = await startFakeModelEndpoint(PORT);
});

test.afterAll(async () => {
  await new Promise((resolve) => endpoint.close(resolve));
});

test('a writer tests a connection, saves it, finds it again without its key, and removes it', async ({ page }) => {
  await signedIn(page);

  await test.step('Settings opens the model connection screen with an empty form', async () => {
    await page.getByRole('link', { name: 'Settings' }).click();
    await expect(page).toHaveURL(/\/settings\/model$/);
    await expect(page.getByRole('heading', { name: 'Model connection', level: 1 })).toBeVisible();
    await expect(page.getByLabel('Connection name')).toHaveValue('My model');
    await expect(page.getByRole('heading', { name: 'Test result' })).toHaveCount(0);
  });

  await test.step('the connection is tested and every capability is reported', async () => {
    await page.getByLabel('Base URL').fill(`http://127.0.0.1:${PORT}/v1`);
    await page.getByLabel(/^API key/).fill(KEY);
    await page.getByLabel('Model identifier').fill('example-model');
    await page.getByRole('button', { name: 'Test connection' }).click();

    await expect(page.getByText('This connection works.')).toBeVisible({ timeout: 60_000 });
    const rows = page.getByRole('region', { name: 'Test result' }).getByRole('listitem');
    await expect(rows).toHaveCount(5);
    await expect(rows.nth(0)).toContainText('Endpoint reachable, key accepted');
    await expect(rows.nth(1)).toContainText('Chat completion with this model');
    await expect(rows.nth(2)).toContainText('Structured output');
    await expect(rows.nth(3)).toContainText('Streaming responses');
    await expect(rows.nth(4)).toContainText('Model list');
    await expect(page.getByText('This endpoint lists 2 models.')).toBeVisible();
  });

  await test.step('saving says so and clears the key field', async () => {
    await page.getByRole('button', { name: 'Save', exact: true }).click();
    await expect(page.getByText('Saved.')).toBeVisible();
    await expect(page.getByLabel(/^API key/)).toHaveValue('');
  });

  await test.step('after a reload the fields are filled, the key is not, and the stored result is shown', async () => {
    await page.reload();
    await expect(page.getByLabel('Base URL')).toHaveValue(`http://127.0.0.1:${PORT}/v1`);
    await expect(page.getByLabel('Model identifier')).toHaveValue('example-model');
    await expect(page.getByLabel(/^API key/)).toHaveValue('');
    await expect(page.getByLabel(/^API key/)).toHaveAttribute('placeholder', 'A key is saved. Type to replace it.');
    await expect(page.getByText('This connection works.')).toBeVisible();
    await expect(page.getByText(/Tested just now\./)).toBeVisible();
    expect(await page.content()).not.toContain(KEY);
  });

  await test.step('a changed model marks the result as for earlier settings', async () => {
    await page.getByLabel('Model identifier').fill('other-model');
    await expect(page.getByText(/Result for the settings before your changes/)).toBeVisible();
  });

  await test.step('removing the connection brings back the empty form', async () => {
    await page.getByRole('button', { name: 'Remove connection' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Remove connection' }).click();
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await expect(page.getByLabel('Connection name')).toHaveValue('My model');
    await expect(page.getByLabel('Base URL')).toHaveValue('');
    await expect(page.getByLabel('Model identifier')).toHaveValue('');
    await expect(page.getByRole('heading', { name: 'Test result' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Remove connection' })).toHaveCount(0);
  });
});
