/**
 * An automated floor for accessibility: the main screens, and a dialog, in a
 * real browser in both colour schemes, checked by axe-core against WCAG 2.2 A
 * and AA and its best practices. Serious and critical findings fail the run.
 *
 * It is a floor and not the whole of the work: axe cannot tell that a focus
 * order is sensible or a name is a good one. The unit tests hold those.
 */
import type { Server } from 'node:http';

import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

import { startFakeModelEndpoint } from './fakeModelEndpoint';
import { article, saveStatus, signedIn } from './helpers';

const PORT = 8075;

let endpoint: Server;

test.beforeAll(async () => {
  endpoint = await startFakeModelEndpoint(PORT, { scripted: true });
});

test.afterAll(async () => {
  await new Promise((resolve) => endpoint.close(resolve));
});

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

/** The specs after this one expect no project and no model connection, so what this one made is removed again. */
async function cleanUp(page: Page, projectId: string | null) {
  await page.evaluate(async (project) => {
    const token = document.cookie.split('; ').find((cookie) => cookie.startsWith('groundscribe_csrf='))?.split('=')[1] ?? '';
    const headers = { 'X-CSRF-Token': decodeURIComponent(token) };
    if (project) await fetch(`/api/projects/${project}`, { method: 'DELETE', headers });
    await fetch('/api/settings/model-connection', { method: 'DELETE', headers });
  }, projectId);
}

/** Selects `wanted` the way a mouse drag would leave it, inside the focused article. */
async function select(page: Page, wanted: string) {
  await article(page).focus();
  await article(page).evaluate((root, words) => {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const at = node.textContent?.indexOf(words) ?? -1;
      if (at < 0) continue;
      const range = document.createRange();
      range.setStart(node, at);
      range.setEnd(node, at + words.length);
      window.getSelection()?.removeAllRanges();
      window.getSelection()?.addRange(range);
      return;
    }
    throw new Error(`"${words}" is not in the article`);
  }, wanted);
}

for (const scheme of ['light', 'dark'] as const) {
  test.describe(`in the ${scheme} colour scheme`, () => {
    test.use({ colorScheme: scheme });

    test('the first screen, and every screen of a signed-in writer, have no serious findings', async ({ page }) => {
      // A model connection to test, and a revision to wait for, besides the many screens.
      test.setTimeout(180_000);
      let projectId: string | null = null;
      let articleId: string | null = null;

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
          await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
          [, projectId = null, articleId = null] = /\/projects\/([^/]+)\/articles\/([^/]+)\/editor$/.exec(page.url()) ?? [];
          await page.goto('/projects');
          await expect(page.getByRole('button', { name: /^Delete/ }).first()).toBeVisible();
          await expectAccessible(page);
        });

        await test.step('the project page, with its articles and sources, and the dialog that asks before an article is deleted', async () => {
          await page.goto(`/projects/${projectId}`);
          await expect(page.getByRole('heading', { name: 'Articles', level: 2 })).toBeVisible();
          await expectAccessible(page);

          await page.getByRole('button', { name: /^Delete/ }).first().click();
          await expect(page.getByRole('dialog', { name: 'Delete this article?' })).toBeVisible();
          await expectAccessible(page);
          await page.keyboard.press('Escape');
          await expect(page.getByRole('dialog')).toHaveCount(0);
        });

        await test.step('the dialog that asks before a project is deleted', async () => {
          await page.goto('/projects');
          await page.getByRole('button', { name: /^Delete/ }).first().click();
          await expect(page.getByRole('dialog')).toBeVisible();
          await expectAccessible(page);
          await page.keyboard.press('Escape');
          await expect(page.getByRole('dialog')).toHaveCount(0);
        });

        await test.step('the editor with its claims, sources and evidence', async () => {
          await page.goto(`/projects/${projectId}/articles/${articleId}/editor`);
          await article(page).click();
          await page.keyboard.type('Overlap helps multi-hop questions. We kept it.');
          await expect(saveStatus(page)).toContainText(/Saved, revision \d+/, { timeout: 15_000 });
          await expect(page.getByRole('complementary').first()).toBeVisible();
          await expectAccessible(page);
        });

        await test.step('the editor with the menu that switches article open', async () => {
          await page.getByRole('button', { name: 'Switch article' }).click();
          await expect(page.getByRole('menu', { name: 'Switch article' })).toBeVisible();
          await expectAccessible(page);
          await page.keyboard.press('Escape');
        });

        await test.step('the editor with the comments tab open', async () => {
          await page.getByRole('tab', { name: /^Comments/ }).click();
          await expect(page.getByRole('region', { name: 'Comments' })).toBeVisible();
          await expectAccessible(page);
        });

        await test.step('the editor with the side panel folded into its rail, and opened again on the comments', async () => {
          await page.getByRole('button', { name: 'Collapse evidence and comments' }).click();
          await expect(page.getByRole('button', { name: 'Expand evidence and comments' })).toBeFocused();
          await expectAccessible(page);
          await page.getByRole('region', { name: 'Review' }).getByRole('button', { name: 'Comments', exact: true }).click();
          await expect(page.getByRole('tab', { name: /^Comments/, selected: true })).toBeFocused();
        });

        await test.step('the editor on a wide window, with comments beside the text, the box to write one in, and a note on the whole article', async () => {
          await page.goto('/settings/model');
          await page.getByLabel('Base URL').fill(`http://127.0.0.1:${PORT}/v1`);
          await page.getByLabel(/^API key/).fill('sk-test-1234');
          await page.getByLabel('Model identifier').fill('example-model');
          await page.getByRole('button', { name: 'Test connection' }).click();
          await expect(page.getByText('This connection works.')).toBeVisible({ timeout: 60_000 });
          await page.getByRole('button', { name: 'Save', exact: true }).click();
          await expect(page.getByText('Saved.')).toBeVisible();

          await page.setViewportSize({ width: 1680, height: 1000 });
          await page.goto(`/projects/${projectId}/articles/${articleId}/editor`);
          const margin = page.getByRole('region', { name: 'Comments beside the text' });
          await expect(margin).toBeAttached();

          await select(page, 'Overlap helps multi-hop questions.');
          await expect(margin.getByRole('button', { name: 'Comment on selection' })).toBeVisible();
          await expectAccessible(page);
          await margin.getByRole('button', { name: 'Comment on selection' }).click();
          await expect(margin.getByRole('form', { name: 'New comment' })).toBeVisible();
          await page.keyboard.type('Say which questions.');
          await expectAccessible(page);
          await page.keyboard.press('Control+Enter');
          await expect(margin.getByRole('listitem').filter({ hasText: 'Say which questions.' })).toBeVisible();
          await margin.getByRole('button', { name: /Say which questions/ }).click();
          await expectAccessible(page);

          await page.getByRole('tab', { name: /^Comments/ }).click();
          const whole = page.getByRole('region', { name: 'Whole article' });
          await whole.getByRole('button', { name: 'Add a note on the whole article' }).click();
          await page.keyboard.type('Make it shorter.');
          await expectAccessible(page);
          await page.keyboard.press('Control+Enter');
          await expect(whole.getByRole('button', { name: 'Revise the article (1 note)' })).toBeEnabled();
          await expectAccessible(page);
        });

        await test.step('the revision while it is written, as a banner over the article, and the review of it', async () => {
          const whole = page.getByRole('region', { name: 'Whole article' });
          await whole.getByRole('button', { name: 'Revise the article (1 note)' }).click();
          await expect(whole.getByText('Revising the article…')).toBeVisible();
          await expectAccessible(page);

          await expect(page.getByText('A revision of the article is ready.', { exact: true })).toBeVisible({ timeout: 60_000 });
          await expectAccessible(page);
          await page.getByRole('button', { name: 'Review the revision' }).first().click();
          await expect(page.getByRole('dialog', { name: 'Review the revision' })).toBeVisible();
          await expectAccessible(page);
          await page.keyboard.press('Escape');
          await expect(page.getByRole('dialog')).toHaveCount(0);
          await page.setViewportSize({ width: 1280, height: 720 });
        });

        await test.step('the review: the form that asks for one, the verdict and the notes, and the notes that were decided', async () => {
          await page.getByRole('button', { name: 'Review article' }).click();
          const form = page.getByRole('dialog', { name: 'Review the article' });
          await expect(form).toBeVisible();
          await expectAccessible(page);

          await form.getByRole('textbox', { name: /A line for your editor/ }).fill('For engineers.');
          await form.getByRole('button', { name: 'Start review' }).click();
          const notes = page.getByRole('region', { name: 'Notes from the editor' });
          await expect(notes.getByText('Nearly ready: a few things to settle first.')).toBeVisible({ timeout: 60_000 });
          await expectAccessible(page);

          await notes.getByRole('listitem').first().getByRole('button', { name: 'Discard' }).click();
          await notes.getByRole('button', { name: '1 discarded' }).click();
          await expect(notes.getByRole('list', { name: 'Decided notes' })).toBeVisible();
          await expectAccessible(page);
        });

        await test.step('the model calls of the project: the list, an operation with its calls, a call, and the list under Settings', async () => {
          await page.goto(`/projects/${projectId}/model-calls`);
          await expect(page.getByRole('heading', { name: 'Model calls', level: 1 })).toBeVisible();
          await expect(page.getByRole('table', { name: 'Model calls' })).toBeVisible();
          await expectAccessible(page);

          await page.getByRole('table', { name: 'Model calls' }).getByRole('link', { name: 'Review' }).first().click();
          await expect(page.getByRole('heading', { name: 'Review', level: 1 })).toBeVisible();
          await expectAccessible(page);

          await page.getByRole('link', { name: 'Call 1' }).click();
          await expect(page.getByRole('heading', { name: 'Call 1', level: 1 })).toBeVisible();
          await expect(page.getByRole('list', { name: 'Messages sent' })).toBeVisible();
          await page.getByRole('button', { name: /Settings the call was made under/ }).click();
          await expectAccessible(page);

          await page.goto('/settings/model-calls');
          await expect(page.getByRole('table', { name: 'Model calls' })).toBeVisible();
          await expectAccessible(page);
        });

        for (const [name, path, heading] of [
          ['Sources', 'sources', 'Sources'],
          ['the brief for a draft', 'articles/ARTICLE/draft', 'Draft from your sources'],
          ['Versions', 'articles/ARTICLE/versions', 'Versions'],
          ['Export', 'articles/ARTICLE/export', 'Export'],
        ] as const) {
          await test.step(name, async () => {
            await page.goto(`/projects/${projectId}/${path.replace('ARTICLE', articleId ?? '')}`);
            await expect(page.getByRole('heading', { name: heading, level: 1 })).toBeVisible();
            await expectAccessible(page);
          });
        }

        for (const [name, path, heading] of [
          ['the model connection', '/settings/model', 'Model connection'],
          ['the password', '/settings/password', 'Password'],
          ['the active sessions', '/settings/sessions', 'Active sessions'],
          ['the access keys', '/settings/access-keys', 'Access keys'],
          ['the accounts of the administrator', '/settings/accounts', 'Accounts'],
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

    test('the editor, with its menu and a sheet open, Projects, the project page and Sources have no serious findings', async ({ page }) => {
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
          await expect(page).toHaveURL(/\/projects\/[^/]+\/articles\/[^/]+\/editor$/);
          projectId = /\/projects\/([^/]+)\/articles\/([^/]+)\/editor$/.exec(page.url())?.[1] ?? null;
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

        await test.step('the project page', async () => {
          await page.goto(`/projects/${projectId}`);
          await expect(page.getByRole('heading', { name: 'Articles', level: 2 })).toBeVisible();
          await expectAccessible(page);
        });

        await test.step('Sources', async () => {
          await page.goto(`/projects/${projectId}/sources`);
          await expect(page.getByRole('heading', { name: 'Sources', level: 1 })).toBeVisible();
          await expectAccessible(page);
        });

        await test.step('the model calls of the project, which has none, and under Settings, where the runs of the earlier tests are cards', async () => {
          await page.goto(`/projects/${projectId}/model-calls`);
          await expect(page.getByRole('heading', { name: 'No model calls yet' })).toBeVisible();
          await expectAccessible(page);

          await page.goto('/settings/model-calls');
          await expect(page.getByRole('heading', { name: 'Model calls', level: 1 })).toBeVisible();
          await expect(page.getByRole('list', { name: 'Model calls' }).or(page.getByRole('heading', { name: 'No model calls yet' }))).toBeVisible();
          await expectAccessible(page);
        });
      } finally {
        await cleanUp(page, projectId);
      }
    });
  });
}
