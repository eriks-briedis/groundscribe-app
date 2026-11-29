/**
 * An automated floor for accessibility: the main screens, and a dialog, in a
 * real browser in both colour schemes, checked by axe-core against WCAG 2.2 A
 * and AA and its best practices. Serious and critical findings fail the run.
 *
 * It is a floor and not the whole of the work: axe cannot tell that a focus
 * order is sensible or a name is a good one. The unit tests hold those.
 */
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

import { article, saveStatus, signedIn } from './helpers';

const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'];

/** What a person would have to fix, one line each, so a failed run says where to look. */
async function seriousFindings(page: Page): Promise<string[]> {
  const { violations } = await new AxeBuilder({ page }).withTags(TAGS).analyze();
  return violations
    .filter((violation) => violation.impact === 'serious' || violation.impact === 'critical')
    .flatMap((violation) =>
      violation.nodes.map((node) => `${violation.id} (${violation.impact}) at ${node.target.join(' ')}: ${node.failureSummary?.split('\n')[1]?.trim() ?? violation.help}`),
    );
}

async function expectAccessible(page: Page) {
  expect(await seriousFindings(page)).toEqual([]);
}

/** The specs after this one expect no project, so the one this made is removed again. */
async function cleanUp(page: Page, projectId: string | null) {
  if (!projectId) return;
  await page.evaluate(async (project) => {
    const token = document.cookie.split('; ').find((cookie) => cookie.startsWith('groundscribe_csrf='))?.split('=')[1] ?? '';
    await fetch(`/api/projects/${project}`, { method: 'DELETE', headers: { 'X-CSRF-Token': decodeURIComponent(token) } });
  }, projectId);
}

for (const scheme of ['light', 'dark'] as const) {
  test.describe(`in the ${scheme} colour scheme`, () => {
    test.use({ colorScheme: scheme });

    test('the first screen, and every screen of a signed-in writer, have no serious findings', async ({ page }) => {
      let projectId: string | null = null;

      try {
        await test.step('the first screen, which is setup on a new server and sign-in after that', async () => {
          await page.goto('/');
          await expect(page).toHaveURL(/\/(setup|sign-in)$/);
          await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
          await expectAccessible(page);
        });

        await test.step('Projects, without one and with one', async () => {
          await signedIn(page);
          await expect(page.getByRole('heading', { name: 'Projects', level: 1 })).toBeVisible();
          await expectAccessible(page);

          await page.getByRole('button', { name: 'New project' }).first().click();
          await expect(page).toHaveURL(/\/projects\/[^/]+\/editor$/);
          projectId = /\/projects\/([^/]+)\/editor$/.exec(page.url())?.[1] ?? null;
          await page.goto('/projects');
          await expect(page.getByRole('button', { name: /^Delete/ }).first()).toBeVisible();
          await expectAccessible(page);
        });

        await test.step('the dialog that asks before a project is deleted', async () => {
          await page.getByRole('button', { name: /^Delete/ }).first().click();
          await expect(page.getByRole('dialog')).toBeVisible();
          await expectAccessible(page);
          await page.keyboard.press('Escape');
          await expect(page.getByRole('dialog')).toHaveCount(0);
        });

        await test.step('the editor with its claims, sources and evidence', async () => {
          await page.goto(`/projects/${projectId}/editor`);
          await article(page).click();
          await page.keyboard.type('Overlap helps multi-hop questions. We kept it.');
          await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });
          await expect(page.getByRole('complementary').first()).toBeVisible();
          await expectAccessible(page);
        });

        await test.step('the editor with the comments tab open', async () => {
          await page.getByRole('tab', { name: /^Comments/ }).click();
          await expect(page.getByRole('region', { name: 'Comments' })).toBeVisible();
          await expectAccessible(page);
        });

        for (const [name, path, heading] of [
          ['Sources', 'sources', 'Sources'],
          ['the brief for a draft', 'draft', 'Draft from your sources'],
          ['Versions', 'versions', 'Versions'],
          ['Export', 'export', 'Export'],
        ] as const) {
          await test.step(name, async () => {
            await page.goto(`/projects/${projectId}/${path}`);
            await expect(page.getByRole('heading', { name: heading, level: 1 })).toBeVisible();
            await expectAccessible(page);
          });
        }

        for (const [name, path, heading] of [
          ['the model connection', '/settings/model', 'Model connection'],
          ['the password', '/settings/password', 'Password'],
          ['the active sessions', '/settings/sessions', 'Active sessions'],
          ['the accounts of the administrator', '/admin/accounts', 'Accounts'],
          ['a page that does not exist', '/no-such-page', 'Page not found'],
        ] as const) {
          await test.step(name, async () => {
            await page.goto(path);
            await expect(page.getByRole('heading', { name: heading, level: 1 })).toBeVisible();
            await expectAccessible(page);
          });
        }
      } finally {
        await cleanUp(page, projectId);
      }
    });
  });
}

for (const scheme of ['light', 'dark'] as const) {
  test.describe(`on a phone in the ${scheme} colour scheme`, () => {
    test.use({ colorScheme: scheme, viewport: { width: 390, height: 844 }, hasTouch: true });

    test('the editor, with its menu and a sheet open, Projects and Sources have no serious findings', async ({ page }) => {
      let projectId: string | null = null;

      try {
        await test.step('Projects, with the compact header and its menu', async () => {
          await signedIn(page);
          await expect(page.getByRole('heading', { name: 'Projects', level: 1 })).toBeVisible();
          await expectAccessible(page);

          await page.getByRole('button', { name: 'More', exact: true }).click();
          await expect(page.getByRole('menu', { name: 'More' })).toBeVisible();
          await expectAccessible(page);
          await page.keyboard.press('Escape');
        });

        await test.step('the editor, with the toolbar that scrolls sideways', async () => {
          await page.getByRole('button', { name: 'New project' }).first().click();
          await expect(page).toHaveURL(/\/projects\/[^/]+\/editor$/);
          projectId = /\/projects\/([^/]+)\/editor$/.exec(page.url())?.[1] ?? null;
          await article(page).click();
          await page.keyboard.type('Overlap helps multi-hop questions. We kept it.');
          await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });
          await expectAccessible(page);
        });

        await test.step('the editor with its menu open', async () => {
          await page.getByRole('button', { name: 'More', exact: true }).click();
          await expect(page.getByRole('menu', { name: 'More' })).toBeVisible();
          await expectAccessible(page);
          await page.keyboard.press('Escape');
        });

        await test.step('the editor with the claims and sources sheet open', async () => {
          await page.getByRole('button', { name: 'More', exact: true }).click();
          await page.getByRole('menuitem', { name: 'Claims and sources' }).click();
          await expect(page.getByRole('dialog', { name: 'Claims and sources' })).toBeVisible();
          await expectAccessible(page);
          await page.keyboard.press('Escape');
        });

        await test.step('the editor with the comments sheet open', async () => {
          await page.getByRole('button', { name: 'More', exact: true }).click();
          await page.getByRole('menuitem', { name: /^Comments/ }).click();
          await expect(page.getByRole('dialog', { name: 'Comments' })).toBeVisible();
          await expectAccessible(page);
          await page.keyboard.press('Escape');
        });

        await test.step('Sources', async () => {
          await page.goto(`/projects/${projectId}/sources`);
          await expect(page.getByRole('heading', { name: 'Sources', level: 1 })).toBeVisible();
          await expectAccessible(page);
        });
      } finally {
        await cleanUp(page, projectId);
      }
    });
  });
}
