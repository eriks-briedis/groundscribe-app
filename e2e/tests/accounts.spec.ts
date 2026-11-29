/**
 * Accounts from first run to a disabled account, in a real browser against the
 * real API: the administrator in one browser, a writer in another.
 */
import { expect, test, type Page } from '@playwright/test';

const ADMIN_PASSWORD = 'first administrator passphrase';
const WRITER_FIRST_PASSWORD = 'the passphrase from setup';
const WRITER_PASSWORD = 'a changed long passphrase';

const password = (page: Page, label = 'Password') => page.getByLabel(label, { exact: true });

async function signIn(page: Page, login: string, secret: string) {
  await page.getByLabel('Sign-in name').fill(login);
  await password(page).fill(secret);
  await password(page).press('Enter');
}

test('an administrator sets the server up, invites a writer, and later disables them', async ({
  browser,
}) => {
  const adminContext = await browser.newContext({ permissions: ['clipboard-read', 'clipboard-write'] });
  const admin = await adminContext.newPage();
  const writerContext = await browser.newContext();
  const writer = await writerContext.newPage();

  await test.step('first run creates the administrator and lands on Projects', async () => {
    await admin.goto('/');
    await expect(admin).toHaveURL(/\/setup$/);
    await admin.getByLabel('Display name').fill('Admin');
    await admin.getByLabel('Sign-in name').fill('admin');
    await password(admin).fill(ADMIN_PASSWORD);
    await password(admin, 'Repeat password').fill(ADMIN_PASSWORD);
    await password(admin, 'Repeat password').press('Enter');

    await expect(admin).toHaveURL(/\/projects$/);
    await expect(admin.getByText('Admin · Administrator')).toBeVisible();
  });

  let link = '';
  await test.step('the administrator creates the Writer account and copies its setup link', async () => {
    await expect(admin.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Accounts' })).toHaveCount(0);
    await admin.getByRole('link', { name: 'Settings' }).click();
    await admin.getByRole('navigation', { name: 'Settings' }).getByRole('link', { name: 'Accounts' }).click();
    await expect(admin).toHaveURL(/\/settings\/accounts$/);
    await admin.getByLabel('Display name').fill('Writer');
    await admin.getByLabel('Sign-in name').fill('writer');
    await admin.getByRole('button', { name: 'Create account' }).click();

    await expect(admin.getByRole('heading', { name: 'One-time setup link for Writer' })).toBeVisible();
    await expect(admin.getByRole('row', { name: /Writer/ })).toContainText('Created, setup link not used');
    await admin.getByRole('button', { name: 'Copy link' }).click();
    await expect(admin.getByText('Copied.')).toBeVisible();

    link = await admin.evaluate(() => navigator.clipboard.readText());
    expect(link).toMatch(/^http:\/\/127\.0\.0\.1:5185\/setup\/.+/);
  });

  await test.step('the writer opens the link, chooses a password and lands on Projects', async () => {
    await writer.goto(link);
    await expect(writer.getByRole('heading', { name: 'Set up your account' })).toBeVisible();
    await password(writer).fill(WRITER_FIRST_PASSWORD);
    await password(writer, 'Repeat password').fill(WRITER_FIRST_PASSWORD);
    await password(writer, 'Repeat password').press('Enter');

    await expect(writer).toHaveURL(/\/projects$/);
    await expect(writer.getByText('Writer', { exact: true })).toBeVisible();
    await writer.getByRole('link', { name: 'Settings' }).click();
    await expect(writer.getByRole('navigation', { name: 'Settings' })).toBeVisible();
    await expect(writer.getByRole('link', { name: 'Accounts' })).toHaveCount(0);
  });

  await test.step('the link does not work a second time', async () => {
    const again = await writerContext.newPage();
    await again.goto(link);
    await expect(again.getByRole('heading', { name: 'This link does not work' })).toBeVisible();
    await again.close();
  });

  await test.step('the writer changes their password', async () => {
    await writer.goto('/settings/password');
    await password(writer, 'Current password').fill(WRITER_FIRST_PASSWORD);
    await password(writer, 'New password').fill(WRITER_PASSWORD);
    await password(writer, 'Repeat new password').fill(WRITER_PASSWORD);
    await writer.getByRole('button', { name: 'Change password' }).click();

    await expect(writer.getByRole('status')).toContainText('Password changed.');
  });

  await test.step('the sessions list shows this session', async () => {
    await writer.getByRole('link', { name: 'Active sessions' }).click();

    const sessions = writer.getByRole('list', { name: 'Sessions' }).getByRole('listitem');
    await expect(sessions).toHaveCount(1);
    await expect(sessions.first()).toContainText('This session');
    await expect(sessions.first()).toContainText('active now');
  });

  await test.step('the writer signs out; the old password is refused, the new one works', async () => {
    await writer.getByRole('button', { name: 'Sign out', exact: true }).click();
    await expect(writer).toHaveURL(/\/sign-in$/);

    await signIn(writer, 'writer', WRITER_FIRST_PASSWORD);
    await expect(writer.getByRole('alert')).toContainText('The sign-in name or password is not correct.');

    await password(writer).fill(WRITER_PASSWORD);
    await password(writer).press('Enter');
    await expect(writer).toHaveURL(/\/projects$/);
  });

  await test.step('the administrator disables Writer, after being told the consequence', async () => {
    await admin.reload();
    const row = admin.getByRole('row', { name: /Writer/ });
    await expect(row).toContainText('Active');
    await row.getByRole('button', { name: 'Disable' }).click();

    const dialog = admin.getByRole('dialog', { name: 'Disable Writer?' });
    await expect(dialog).toContainText('ends their sessions at once');
    await dialog.getByRole('button', { name: 'Disable account' }).click();

    await expect(row).toContainText('Disabled. Sessions revoked, work kept.');
  });

  await test.step('the writer’s browser is returned to sign-in on its next navigation', async () => {
    await writer.goto('/settings/sessions');

    await expect(writer).toHaveURL(/\/sign-in\?next=%2Fsettings%2Fsessions$/);
    await signIn(writer, 'writer', WRITER_PASSWORD);
    await expect(writer.getByRole('alert')).toContainText('This account is disabled.');
  });
});
