import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';

import type { OpenedDocument, Revision, RevisionDiff } from '@/api/articles';
import { WRITER, address, backendFor, openApp } from '@/test/app';
import { refusal, type RecordedRequest } from '@/test/backend';
import { plantBackup } from '@/test/backups';
import { article, articleOut, project, revision } from '@/test/projects';

const TITLE = 'Notes on a failed retrieval eval';

/** Newest first, the way the server lists them; only the first is the current one. */
function history(...revisions: Partial<Revision>[]): Revision[] {
  return revisions.map((overrides, index) =>
    revision(revisions.length - index, { kind: 'saved', is_head: index === 0, ...overrides }),
  );
}

/** A small history: the current revision, an earlier save, and the start. */
const SHORT = history({}, {}, { kind: 'created' });

const opened = (head: number): OpenedDocument => ({
  article: articleOut({ title: TITLE, revision_ordinal: head }),
  document: article(TITLE, 'Four of our retrieval tests failed on the new index.'),
  etag: `etag-${head}`,
  revision: revision(head),
});

type Block = RevisionDiff['blocks'][number];

const block = (change: Block['change'], block_type: string, block_id: string, ...segments: Block['segments']): Block => ({
  change,
  block_type,
  block_id,
  level: null,
  depth: 0,
  format_changed: false,
  coarse: false,
  segments,
});

const heading = (level: number, change: Block['change'], block_id: string, ...segments: Block['segments']): Block => ({
  ...block(change, 'heading', block_id, ...segments),
  level,
});

function diffOf(ordinal: number, head: number, blocks: Block[], overrides: Partial<RevisionDiff> = {}): RevisionDiff {
  return {
    revision: revision(ordinal, { is_head: false }),
    against: revision(head),
    granularity: 'word',
    identical: false,
    only_formatting: false,
    summary: { words_added: 12, words_removed: 3 },
    blocks,
    ...overrides,
  };
}

const PLAIN_DIFF = (ordinal: number, head: number) =>
  diffOf(ordinal, head, [
    heading(1, 'unchanged', 'h-1', { op: 'equal', text: TITLE }),
    block(
      'changed',
      'paragraph',
      'p-1',
      { op: 'equal', text: 'The reranker was ' },
      { op: 'delete', text: 'switched off' },
      { op: 'insert', text: 'off' },
      { op: 'equal', text: ' for this run.' },
    ),
  ]);

interface Served {
  revisions?: Revision[];
  document?: OpenedDocument;
  diff?: (request: RecordedRequest) => unknown;
  extra?: Parameters<typeof backendFor>[1];
}

/** The server for one article's history. */
function versionsBackend({ revisions = SHORT, document, diff, extra = {} }: Served = {}) {
  const head = revisions.find((entry) => entry.is_head)?.ordinal ?? 1;
  const routes: Record<string, unknown> = {
    '/projects/p-1/articles/a-1/document': document ?? opened(head),
    '/projects/p-1/articles/a-1/revisions': revisions,
    ...extra,
  };
  for (const entry of revisions) {
    routes[`/projects/p-1/articles/a-1/revisions/${entry.ordinal}/diff`] = diff ?? (() => PLAIN_DIFF(entry.ordinal, head));
  }
  return backendFor(WRITER, routes);
}

const diffRequests = (backend: ReturnType<typeof versionsBackend>) =>
  backend.requests.filter((request) => request.path.endsWith('/diff'));

async function openVersions(search = '') {
  openApp(`/projects/p-1/articles/a-1/versions${search}`);
  await screen.findByRole('list', { name: 'Versions' });
}

const item = (name: string | RegExp) => screen.getByRole('button', { name });
const list = () => screen.getByRole('list', { name: 'Versions' });

beforeEach(() => {
  localStorage.clear();
  window.history.replaceState(null, '', '/');
});

describe('the page', () => {
  it('names the article, says where the person is and what is current, and leads back to the editor', async () => {
    versionsBackend();
    await openVersions();

    const header = screen.getByRole('banner');
    expect(within(header).getByText(TITLE)).toBeInTheDocument();
    expect(within(header).getByText('Version history')).toBeInTheDocument();
    expect(within(header).getByText('Current: revision 3')).toBeInTheDocument();
    expect(within(header).getByRole('link', { name: 'Back to editor' })).toHaveAttribute('href', '/projects/p-1/articles/a-1/editor');
    await waitFor(() => expect(document.title).toBe(`${TITLE} — versions · GroundScribe`));
  });

  it('names the project, which leads to its page, before the article', async () => {
    versionsBackend({ extra: { '/projects/p-1': project({ title: 'Retrieval evaluation' }) } });
    await openVersions();

    const header = screen.getByRole('banner');
    expect(await within(header).findByRole('link', { name: 'Retrieval evaluation' })).toHaveAttribute('href', '/projects/p-1');
  });

  it('puts the list beside the version, under a heading that says nothing here needs a model', async () => {
    versionsBackend();
    await openVersions();

    const rail = screen.getByRole('complementary');
    expect(within(rail).getByRole('heading', { name: 'Versions' })).toBeInTheDocument();
    expect(within(rail).getByText(/Saved versions are kept\. While you type, autosaves are merged into one version about every ten minutes\. Nothing here needs a model\./)).toBeInTheDocument();
    expect(within(screen.getByRole('main')).getByText('Revision 2 compared with current')).toBeInTheDocument();
  });

  it('says there are no versions when the history is empty', async () => {
    versionsBackend({ revisions: [] });
    openApp('/projects/p-1/articles/a-1/versions');

    expect(await screen.findByText('No versions yet')).toBeInTheDocument();
  });
});

describe('the list of versions', () => {
  const MIXED = history(
    {},
    { kind: 'autosave' },
    { kind: 'autosave' },
    { kind: 'model_edit', summary: 'Accepted 2 proposed edits' },
    { kind: 'restored', summary: 'Restored revision 1' },
    { kind: 'restored' },
    { kind: 'model_draft', summary: 'From your brief' },
    { kind: 'autosave', name: 'First draft' },
    { kind: 'created' },
  );

  it('describes each revision by how it came about, newest first', async () => {
    versionsBackend({ revisions: MIXED });
    await openVersions('?rev=9');

    expect(item(/^rev 9/)).toHaveTextContent(/^rev 9Saved by you · current/);
    expect(item(/^rev 6/)).toHaveTextContent('Edits by the model');
    expect(item(/^rev 6/)).toHaveTextContent('Accepted 2 proposed edits');
    expect(item(/^rev 5/)).toHaveTextContent('Restored revision 1');
    expect(item(/^rev 4/)).toHaveTextContent('Restored an earlier version');
    expect(item(/^rev 3/)).toHaveTextContent('Draft written by the model');
    expect(item(/^rev 3/)).toHaveTextContent('From your brief');
    expect(item(/^rev 2/)).toHaveTextContent('Autosaved');
    expect(item(/^rev 2/)).toHaveTextContent('First draft');
    expect(item(/^rev 1/)).toHaveTextContent('Article created');
  });

  it('marks only the current revision as current', async () => {
    versionsBackend({ revisions: MIXED });
    await openVersions();

    expect(within(list()).getAllByText(/· current/)).toHaveLength(1);
    expect(item(/^rev 9/)).toHaveTextContent('· current');
  });

  it('shows a name as a badge, and when each revision was made', async () => {
    versionsBackend({ revisions: history({}, { name: 'First draft' }, { kind: 'created' }) });
    await openVersions();

    const named = item(/^rev 2/);
    expect(within(named).getByText('First draft')).toHaveClass('badge');
    expect(named.querySelector('time')).toHaveAttribute('datetime', '2026-03-01T10:00:00Z');
    expect(within(item(/^rev 3/)).queryByText('First draft')).not.toBeInTheDocument();
  });
});

describe('autosaves in the list', () => {
  const RUNS = history({}, { kind: 'autosave' }, { kind: 'autosave' }, { kind: 'autosave' }, { kind: 'saved' }, { kind: 'autosave' }, { kind: 'created' });

  it('folds consecutive unnamed autosaves into one button, except the selected one', async () => {
    versionsBackend({ revisions: RUNS });
    await openVersions();

    // Revision 6 is selected by default, so it stays and the other two fold.
    expect(item(/^rev 6/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^rev 5/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^rev 4/ })).not.toBeInTheDocument();
    expect(item('Show 2 earlier autosaves')).toBeInTheDocument();
    expect(item('Show 1 earlier autosave')).toBeInTheDocument();
    expect(item(/^rev 3/)).toHaveTextContent('Saved by you');
  });

  it('shows the folded autosaves in place when asked, and keeps them shown', async () => {
    versionsBackend({ revisions: RUNS });
    await openVersions();

    await userEvent.click(item('Show 2 earlier autosaves'));

    const numbers = within(list()).getAllByRole('button').map((button) => button.textContent?.slice(0, 5));
    expect(numbers).toEqual(['rev 7', 'rev 6', 'rev 5', 'rev 4', 'rev 3', 'Show ', 'rev 1']);
    expect(screen.queryByRole('button', { name: 'Show 2 earlier autosaves' })).not.toBeInTheDocument();
    expect(item(/^rev 5/)).toHaveFocus();

    await userEvent.click(item(/^rev 4/));
    expect(item(/^rev 5/)).toBeInTheDocument();
  });

  it('keeps a named autosave and the current revision out of the fold', async () => {
    versionsBackend({ revisions: history({ kind: 'autosave' }, { kind: 'autosave' }, { kind: 'autosave', name: 'Before the cut' }, { kind: 'autosave' }) });
    await openVersions();

    expect(item(/^rev 4.*current/)).toBeInTheDocument();
    expect(item(/^rev 2.*Before the cut/)).toBeInTheDocument();
    expect(item(/^rev 3/)).toBeInTheDocument();
    expect(item('Show 1 earlier autosave')).toBeInTheDocument();
  });
});

describe('choosing a version', () => {
  it('opens on the newest revision that is not the current one', async () => {
    const backend = versionsBackend();
    await openVersions();

    expect(item(/^rev 2/)).toHaveAttribute('aria-current', 'true');
    expect(item(/^rev 3/)).not.toHaveAttribute('aria-current');
    await screen.findByText('Revision 2 compared with current');
    expect(diffRequests(backend).map((request) => request.path)).toEqual(['/projects/p-1/articles/a-1/revisions/2/diff']);
  });

  it('opens on the current revision when it is the only one', async () => {
    versionsBackend({ revisions: history({}) });
    await openVersions();

    expect(item(/^rev 1/)).toHaveAttribute('aria-current', 'true');
    expect(screen.getByText('Revision 1 is the current version')).toBeInTheDocument();
  });

  it('keeps the choice in the address without adding a step to the history', async () => {
    versionsBackend();
    await openVersions();
    const steps = window.history.length;

    await userEvent.click(item(/^rev 1/));

    expect(address()).toBe('/projects/p-1/articles/a-1/versions?rev=1');
    expect(window.history.length).toBe(steps);
    expect(item(/^rev 1/)).toHaveAttribute('aria-current', 'true');
    expect(await screen.findByText('Revision 1 compared with current')).toBeInTheDocument();
  });

  it('shows the revision the address names, also after a reload', async () => {
    const backend = versionsBackend();
    await openVersions('?rev=1');

    expect(item(/^rev 1/)).toHaveAttribute('aria-current', 'true');
    await screen.findByText('Revision 1 compared with current');
    expect(diffRequests(backend).map((request) => request.path)).toEqual(['/projects/p-1/articles/a-1/revisions/1/diff']);
  });

  it.each(['?rev=99', '?rev=abc', '?rev='])('falls back to the default for the address %s', async (search) => {
    versionsBackend();
    await openVersions(search);

    expect(item(/^rev 2/)).toHaveAttribute('aria-current', 'true');
  });
});

describe('the comparison', () => {
  it('says which revision is compared, what the marks mean, and how much changed', async () => {
    const backend = versionsBackend();
    await openVersions();

    const main = screen.getByRole('main');
    expect(await within(main).findByText('Revision 2 compared with current')).toBeInTheDocument();
    expect(within(main).getByText('Struck text is in revision 2 only. Tinted text is in the current revision only.')).toBeInTheDocument();
    expect(await within(main).findByText('+12 words, −3 words')).toBeInTheDocument();
    expect(diffRequests(backend)[0]?.query.get('against')).toBe('head');
  });

  it('says what restoring does, counting from the current revision', async () => {
    versionsBackend();
    await openVersions();

    expect(await screen.findByText('Restoring creates revision 4 with this text and deletes nothing.')).toBeInTheDocument();
  });

  it('draws what is only in the older revision struck, and what is only in the current one tinted', async () => {
    versionsBackend();
    await openVersions();

    const paragraph = (await screen.findByText(/The reranker was/)).closest('p');
    expect(paragraph?.querySelector('del')).toHaveTextContent('Removed: switched off');
    expect(paragraph?.querySelector('ins')).toHaveTextContent('Added: off');
    expect(paragraph).toHaveTextContent('The reranker was Removed: switched offAdded: off for this run.');
    expect(paragraph?.querySelector('del .visually-hidden')).toHaveTextContent('Removed:');
    expect(paragraph?.querySelector('ins .visually-hidden')).toHaveTextContent('Added:');
  });

  it('draws a block that is new as all added, and one that is gone as all removed', async () => {
    versionsBackend({
      diff: () =>
        diffOf(2, 3, [
          block('added', 'paragraph', 'p-2', { op: 'insert', text: 'A paragraph that is new.' }),
          block('removed', 'paragraph', 'p-3', { op: 'delete', text: 'A paragraph that is gone.' }),
        ]),
    });
    await openVersions();

    const added = (await screen.findByText('A paragraph that is new.')).closest('p');
    const removed = screen.getByText('A paragraph that is gone.').closest('p');
    expect(added?.firstElementChild?.tagName).toBe('INS');
    expect(added?.querySelector('del')).toBeNull();
    expect(removed?.firstElementChild?.tagName).toBe('DEL');
    expect(removed?.querySelector('ins')).toBeNull();
    expect(added).toHaveTextContent('Added: A paragraph that is new.');
    expect(removed).toHaveTextContent('Removed: A paragraph that is gone.');
  });

  it('labels a block that moved, and shows an edit made to it', async () => {
    versionsBackend({
      diff: () =>
        diffOf(2, 3, [
          block('moved', 'paragraph', 'p-2', { op: 'equal', text: 'Same words, ' }, { op: 'insert', text: 'new words' }),
          block('unchanged', 'paragraph', 'p-3', { op: 'equal', text: 'Left alone.' }),
        ]),
    });
    await openVersions();

    const moved = (await screen.findByText('Moved')).closest('p');
    expect(moved).toHaveTextContent('MovedSame words, Added: new words');
    expect(screen.getByText('Left alone.').closest('p')).not.toHaveTextContent('Moved');
  });

  it('draws each heading at the level the block says, one below the page\'s own, and code as code', async () => {
    versionsBackend({
      diff: () =>
        diffOf(2, 3, [
          heading(1, 'unchanged', 'h-1', { op: 'equal', text: 'Title' }),
          heading(2, 'changed', 'h-2', { op: 'delete', text: 'Old section ' }, { op: 'insert', text: 'Section' }),
          heading(3, 'removed', 'h-3', { op: 'delete', text: 'Gone' }),
          block('changed', 'codeBlock', 'c-1', { op: 'equal', text: 'run(' }, { op: 'delete', text: 'a' }, { op: 'insert', text: 'b' }, { op: 'equal', text: ')' }),
        ]),
    });
    await openVersions();

    expect(await screen.findByRole('heading', { level: 2, name: 'Title' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 3, name: /Section/ })).toHaveTextContent('Removed: Old section Added: Section');
    expect(screen.getByRole('heading', { level: 4, name: /Gone/ })).toBeInTheDocument();
    const code = screen.getByText(/run\(/).closest('pre');
    expect(code?.querySelector('del')).toHaveTextContent('a');
    expect(code?.querySelector('ins')).toHaveTextContent('b');
  });

  it('says where a block is in a table, and keeps the change in its words', async () => {
    versionsBackend({
      diff: () =>
        diffOf(2, 3, [
          block('changed', 'tableHeader', 'h-1', { op: 'equal', text: 'Passed' }),
          block('changed', 'tableCell', 'c-1', { op: 'delete', text: '6 of 10' }, { op: 'insert', text: '7 of 10' }),
          block('added', 'tableCell', 'c-2', { op: 'insert', text: 'v3' }),
        ]),
    });
    await openVersions();

    expect((await screen.findByText('Table heading')).closest('p')).toHaveTextContent('Table headingPassed');
    expect(screen.getAllByText('Table cell')).toHaveLength(2);
    expect(screen.getByText(/7 of 10/).closest('p')).toHaveTextContent('Table cellRemoved: 6 of 10Added: 7 of 10');
  });

  it.each([
    [0, null],
    [1, 'revision-block--depth-1'],
    [3, 'revision-block--depth-3'],
    [7, 'revision-block--depth-3'],
  ])('indents a block at depth %s with %s', async (depth, indent) => {
    versionsBackend({
      diff: () =>
        diffOf(2, 3, [{ ...block('changed', 'paragraph', 'p-1', { op: 'delete', text: 'Old.' }, { op: 'insert', text: 'New.' }), depth }]),
    });
    await openVersions();

    const paragraph = (await screen.findByText(/Old\./)).closest('p');
    if (indent === null) expect(paragraph).not.toHaveAttribute('class');
    else expect(paragraph).toHaveClass(indent);
  });

  it('says only formatting differs, and marks each block whose formatting changed', async () => {
    versionsBackend({
      diff: () =>
        diffOf(
          2,
          3,
          [
            { ...heading(2, 'changed', 'h-1', { op: 'equal', text: 'Same words' }), format_changed: true },
            block('unchanged', 'paragraph', 'p-1', { op: 'equal', text: 'Left alone.' }),
          ],
          { only_formatting: true },
        ),
    });
    await openVersions();

    expect(
      await screen.findByText(
        'The words are the same. Only formatting or structure differs, for example a heading level, a link or a list.',
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 3 })).toHaveTextContent('Formatting changedSame words');
    expect(screen.getAllByText('Formatting changed')).toHaveLength(1);
  });

  it('does not talk about formatting when the words differ', async () => {
    versionsBackend();
    await openVersions();

    await screen.findByText(/The reranker was/);
    expect(screen.queryByText(/Only formatting or structure differs/)).not.toBeInTheDocument();
    expect(screen.queryByText('Formatting changed')).not.toBeInTheDocument();
  });

  it('labels a block that was compared as a whole paragraph, and shows its old and new text', async () => {
    versionsBackend({
      diff: () =>
        diffOf(2, 3, [
          { ...block('changed', 'paragraph', 'p-1', { op: 'delete', text: 'The whole old text.' }, { op: 'insert', text: 'The whole new text.' }), coarse: true },
          block('changed', 'paragraph', 'p-2', { op: 'delete', text: 'Old.' }, { op: 'insert', text: 'New.' }),
        ]),
    });
    await openVersions();

    const coarse = (await screen.findByText('Compared as a whole paragraph')).closest('p');
    expect(coarse).toHaveTextContent('Compared as a whole paragraphRemoved: The whole old text.Added: The whole new text.');
    expect(screen.getAllByText('Compared as a whole paragraph')).toHaveLength(1);
  });

  it('says so when the article is shown per paragraph because it is large', async () => {
    versionsBackend({
      diff: () => diffOf(2, 3, [block('changed', 'paragraph', 'p-1', { op: 'delete', text: 'Old.' }, { op: 'insert', text: 'New.' })], { granularity: 'block' }),
    });
    await openVersions();

    expect(await screen.findByText('This article is large, so changes are shown per paragraph.')).toBeInTheDocument();
  });

  it('does not mention paragraphs when the comparison is by word', async () => {
    versionsBackend();
    await openVersions();

    await screen.findByText(/The reranker was/);
    expect(screen.queryByText(/shown per paragraph/)).not.toBeInTheDocument();
  });

  it('says there is no difference when nothing changed', async () => {
    versionsBackend({
      diff: () =>
        diffOf(2, 3, [block('unchanged', 'paragraph', 'p-1', { op: 'equal', text: 'Same.' })], {
          identical: true,
          summary: { words_added: 0, words_removed: 0 },
        }),
    });
    await openVersions();

    expect(await screen.findByText('No differences from the current version.')).toBeInTheDocument();
    expect(screen.queryByText('Same.')).not.toBeInTheDocument();
  });

  it('says why the comparison could not be loaded and tries again', async () => {
    let up = false;
    versionsBackend({ diff: () => (up ? PLAIN_DIFF(2, 3) : refusal(500, 'Internal Server Error')) });
    await openVersions();

    const banner = await screen.findByRole('alert');
    expect(banner).toHaveTextContent('This comparison could not be loaded. Internal Server Error');
    up = true;
    await userEvent.click(within(banner).getByRole('button', { name: 'Try again' }));

    expect(await screen.findByText(/The reranker was/)).toBeInTheDocument();
  });
});

describe('the current revision', () => {
  it('is shown as the article, read only, with no comparison and nothing to restore', async () => {
    const backend = versionsBackend();
    await openVersions('?rev=3');

    expect(screen.getByText('Revision 3 is the current version')).toBeInTheDocument();
    const text = await screen.findByRole('textbox', { name: 'Revision 3, the current version' });
    expect(text).toHaveAttribute('aria-readonly', 'true');
    expect(text).toHaveTextContent('Four of our retrieval tests failed on the new index.');
    expect(screen.queryByRole('button', { name: /^Restore revision/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/Struck text/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Restoring creates/)).not.toBeInTheDocument();
    expect(diffRequests(backend)).toHaveLength(0);
  });
});

describe('naming a version', () => {
  const rename = (backend: ReturnType<typeof versionsBackend>) => backend.commands.filter((command) => command.method === 'PATCH');

  it('opens a field, saves the name, and shows it on the list', async () => {
    const backend = versionsBackend({ extra: { '/projects/p-1/articles/a-1/revisions/2': (request: RecordedRequest) => revision(2, { is_head: false, kind: 'saved', name: (request.body as { name: string }).name }) } });
    await openVersions();
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Name this version' }));
    const field = screen.getByRole('textbox', { name: 'Version name' });
    await waitFor(() => expect(field).toHaveFocus());
    await user.type(field, 'First draft');
    await user.click(screen.getByRole('button', { name: 'Save' }));

    expect(rename(backend)).toEqual([expect.objectContaining({ path: '/projects/p-1/articles/a-1/revisions/2', body: { name: 'First draft' } })]);
    expect(within(item(/^rev 2/)).getByText('First draft')).toBeInTheDocument();
    expect(screen.queryByRole('textbox', { name: 'Version name' })).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole('button', { name: 'Rename' })).toHaveFocus());
  });

  it('offers to rename a named version, starting from its name, and to remove the name', async () => {
    versionsBackend({ revisions: history({}, { name: 'First draft' }, { kind: 'created' }) });
    await openVersions();

    expect(await screen.findByRole('button', { name: 'Rename' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Remove name' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Name this version' })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Rename' }));
    expect(screen.getByRole('textbox', { name: 'Version name' })).toHaveValue('First draft');
  });

  it('sends the new name when a named version is renamed', async () => {
    const backend = versionsBackend({
      revisions: history({}, { name: 'First draft' }, { kind: 'created' }),
      extra: { '/projects/p-1/articles/a-1/revisions/2': () => revision(2, { is_head: false, name: 'Second draft' }) },
    });
    await openVersions();
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Rename' }));
    await user.clear(screen.getByRole('textbox', { name: 'Version name' }));
    await user.type(screen.getByRole('textbox', { name: 'Version name' }), 'Second draft');
    await user.click(screen.getByRole('button', { name: 'Save' }));

    expect(rename(backend)[0]?.body).toEqual({ name: 'Second draft' });
    expect(await within(item(/^rev 2/)).findByText('Second draft')).toBeInTheDocument();
    expect(within(item(/^rev 2/)).queryByText('First draft')).not.toBeInTheDocument();
  });

  it('clears the name with Remove name', async () => {
    const backend = versionsBackend({
      revisions: history({}, { name: 'First draft' }, { kind: 'created' }),
      extra: { '/projects/p-1/articles/a-1/revisions/2': () => revision(2, { is_head: false, name: null }) },
    });
    await openVersions();

    await userEvent.click(await screen.findByRole('button', { name: 'Remove name' }));

    expect(rename(backend)[0]?.body).toEqual({ name: null });
    await waitFor(() => expect(within(item(/^rev 2/)).queryByText('First draft')).not.toBeInTheDocument());
    await waitFor(() => expect(screen.getByRole('button', { name: 'Name this version' })).toHaveFocus());
    expect(screen.queryByRole('button', { name: 'Remove name' })).not.toBeInTheDocument();
  });

  it('says beside the field why a name was refused, and keeps what was typed', async () => {
    versionsBackend({ extra: { '/projects/p-1/articles/a-1/revisions/2': () => refusal(422, 'A name has at most 80 characters.') } });
    await openVersions();
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Name this version' }));
    await user.type(screen.getByRole('textbox', { name: 'Version name' }), 'Too long');
    await user.click(screen.getByRole('button', { name: 'Save' }));

    const field = screen.getByRole('textbox', { name: 'Version name' });
    expect(field).toBeInvalid();
    expect(field).toHaveValue('Too long');
    expect(await screen.findByText('A name has at most 80 characters.')).toBeInTheDocument();
  });

  it('leaves the name alone on Cancel', async () => {
    const backend = versionsBackend();
    await openVersions();
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Name this version' }));
    await user.type(screen.getByRole('textbox', { name: 'Version name' }), 'Nope');
    await user.click(screen.getByRole('button', { name: 'Cancel' }));

    expect(backend.commands).toHaveLength(0);
    await waitFor(() => expect(screen.getByRole('button', { name: 'Name this version' })).toHaveFocus());
  });

  it('can name the current revision too', async () => {
    versionsBackend();
    await openVersions('?rev=3');

    expect(await screen.findByRole('button', { name: 'Name this version' })).toBeInTheDocument();
  });
});

describe('restoring a version', () => {
  const posts = (backend: ReturnType<typeof versionsBackend>) => backend.commands.filter((command) => command.method === 'POST');

  const restoreRoute = (answer: (request: RecordedRequest) => unknown) => ({
    '/projects/p-1/articles/a-1/revisions/2/restore': answer,
  });

  it('asks first, and says what restoring does', async () => {
    const backend = versionsBackend();
    await openVersions();

    await userEvent.click(await screen.findByRole('button', { name: 'Restore revision 2' }));

    const dialog = screen.getByRole('dialog', { name: 'Restore revision 2?' });
    expect(dialog).toHaveTextContent('The article becomes this version as a new revision. Nothing is deleted, and you can come back to the current one.');
    expect(within(dialog).getByRole('button', { name: 'Restore' })).toBeInTheDocument();
    expect(posts(backend)).toHaveLength(0);
  });

  it('does nothing when the person cancels', async () => {
    const backend = versionsBackend();
    await openVersions();

    await userEvent.click(await screen.findByRole('button', { name: 'Restore revision 2' }));
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(backend.commands).toHaveLength(0);
    expect(address()).toBe('/projects/p-1/articles/a-1/versions');
  });

  it('restores on the current etag of the article and goes to the editor', async () => {
    const backend = versionsBackend({
      extra: restoreRoute(() => ({ etag: 'etag-4', revision: revision(4, { kind: 'restored' }), document: article(TITLE, 'Restored text.') })),
    });
    await openVersions();

    await userEvent.click(await screen.findByRole('button', { name: 'Restore revision 2' }));
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Restore' }));

    await waitFor(() => expect(address()).toBe('/projects/p-1/articles/a-1/editor'));
    expect(posts(backend)).toHaveLength(1);
    expect(posts(backend)[0]).toMatchObject({ path: '/projects/p-1/articles/a-1/revisions/2/restore', body: { base_etag: 'etag-3', force: false } });
  });

  it('leaves the writer where they went when the restore finishes after they left', async () => {
    let finish: (answer: unknown) => void = () => undefined;
    const backend = versionsBackend({ extra: restoreRoute(() => new Promise((resolve) => (finish = resolve))) });
    await openVersions();

    await userEvent.click(await screen.findByRole('button', { name: 'Restore revision 2' }));
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Restore' }));
    await waitFor(() => expect(posts(backend)).toHaveLength(1));
    act(() => window.history.pushState(null, '', '/projects/p-1/sources'));
    await act(async () => finish({ etag: 'etag-4', revision: revision(4, { kind: 'restored' }), document: article(TITLE, 'Restored text.') }));

    expect(window.location.pathname).toBe('/projects/p-1/sources');
  });

  it('says the article changed, and never overwrites it, when the server refuses the restore', async () => {
    const backend = versionsBackend({
      extra: restoreRoute(
        () =>
          new Response(
            JSON.stringify({ detail: 'The article changed.', current_etag: 'etag-elsewhere', current_revision: revision(9) }),
            { status: 409, headers: { 'content-type': 'application/json' } },
          ),
      ),
    });
    await openVersions();

    await userEvent.click(await screen.findByRole('button', { name: 'Restore revision 2' }));
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Restore' }));

    const banner = await screen.findByText('The article changed while you were here. Check the current version before restoring.');
    expect(banner.closest('[role="status"]')).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(address()).toBe('/projects/p-1/articles/a-1/versions');
    expect(posts(backend)).toHaveLength(1);
    expect(posts(backend).every((request) => (request.body as { force: boolean }).force === false)).toBe(true);
  });

  it('loads everything again from Reload versions, and the warning goes', async () => {
    let head = 3;
    const backend = versionsBackend({
      extra: {
        '/projects/p-1/articles/a-1/document': () => opened(head),
        '/projects/p-1/articles/a-1/revisions': () => history(...Array.from({ length: head }, () => ({}))),
        ...restoreRoute(
          () =>
            new Response(JSON.stringify({ detail: 'The article changed.', current_etag: 'etag-elsewhere', current_revision: revision(4) }), {
              status: 409,
              headers: { 'content-type': 'application/json' },
            }),
        ),
      },
    });
    await openVersions();
    await userEvent.click(await screen.findByRole('button', { name: 'Restore revision 2' }));
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Restore' }));
    await screen.findByText(/The article changed while you were here/);
    head = 4;

    await userEvent.click(screen.getByRole('button', { name: 'Reload versions' }));

    expect(await screen.findByText('Current: revision 4')).toBeInTheDocument();
    expect(screen.queryByText(/The article changed while you were here/)).not.toBeInTheDocument();
    expect(backend.requests.filter((request) => request.path === '/projects/p-1/articles/a-1/revisions')).toHaveLength(2);
  });

  it('says why the restore failed in the dialog, and keeps it open', async () => {
    versionsBackend({ extra: restoreRoute(() => refusal(500, 'Internal Server Error')) });
    await openVersions();

    await userEvent.click(await screen.findByRole('button', { name: 'Restore revision 2' }));
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Restore' }));

    expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent('Internal Server Error');
  });
});

describe('the notice about unsaved text', () => {
  const NOTICE = 'This browser has changes to this article that are not saved yet, so they are not shown here.';

  it('is shown at the top, with a way to the editor, when this browser holds text that is not saved', async () => {
    plantBackup(WRITER.id, 'a-1', 'tab-b', { baseEtag: 'etag-3', document: article(TITLE, 'Unsaved.'), storedAt: '2026-03-01T10:00:00Z' });
    versionsBackend();
    await openVersions();

    const notice = screen.getByText(NOTICE).closest('[role="status"]') as HTMLElement;
    expect(within(notice).getByRole('link', { name: 'Open the editor' })).toHaveAttribute('href', '/projects/p-1/articles/a-1/editor');
    expect(within(screen.getByRole('main')).getByText(NOTICE)).toBeInTheDocument();
  });

  it('is shown for a copy that an earlier version of the app kept', async () => {
    localStorage.setItem(
      'groundscribe:unsaved:a-1',
      JSON.stringify({ version: 1, baseEtag: 'etag-3', document: article(TITLE, 'Unsaved.'), storedAt: '2026-03-01T10:00:00Z' }),
    );
    versionsBackend();
    await openVersions();

    expect(screen.getByText(NOTICE)).toBeInTheDocument();
  });

  it('is not shown for text that somebody else kept in this browser', async () => {
    plantBackup('u-writer2', 'a-1', 'tab-b', { baseEtag: 'etag-3', document: article(TITLE, 'Unsaved.'), storedAt: '2026-03-01T10:00:00Z' });
    versionsBackend();
    await openVersions();

    expect(screen.queryByText(NOTICE)).not.toBeInTheDocument();
  });

  it('is not shown when nothing is kept', async () => {
    localStorage.clear();
    versionsBackend();
    await openVersions();

    expect(screen.queryByText(NOTICE)).not.toBeInTheDocument();
  });
});

describe('restoring after the article changed elsewhere', () => {
  /** A server whose article moves on to `etag-4` when the test says so, and which refuses a restore based on any other etag. */
  function movingServer() {
    const state = { etag: 'etag-3' };
    const backend = versionsBackend({
      extra: {
        '/projects/p-1/articles/a-1/document': () => ({ ...opened(3), etag: state.etag }),
        '/projects/p-1/articles/a-1/revisions/2/restore': (request: RecordedRequest) =>
          (request.body as { base_etag: string }).base_etag === state.etag
            ? { etag: 'etag-5', revision: revision(4, { kind: 'restored' }), document: article(TITLE, 'Restored text.') }
            : new Response(
                JSON.stringify({ detail: 'The article changed.', current_etag: state.etag, current_revision: revision(4) }),
                { status: 409, headers: { 'content-type': 'application/json' } },
              ),
      },
    });
    return { backend, changeElsewhere: () => (state.etag = 'etag-4') };
  }

  const restores = (backend: ReturnType<typeof versionsBackend>) =>
    backend.commands.filter((command) => command.path === '/projects/p-1/articles/a-1/revisions/2/restore');
  const confirmRestore = async () => {
    await userEvent.click(await screen.findByRole('button', { name: 'Restore revision 2' }));
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Restore' }));
  };

  it('sends the etag the page was loaded with, and reads the article only once', async () => {
    const { backend, changeElsewhere } = movingServer();
    await openVersions();
    changeElsewhere();

    await confirmRestore();
    await screen.findByText(/The article changed while you were here/);

    expect(restores(backend)[0]?.body).toMatchObject({ base_etag: 'etag-3', force: false });
    expect(backend.requests.filter((request) => request.path === '/projects/p-1/articles/a-1/document')).toHaveLength(1);
  });

  it('is refused, with the warning and nothing restored, when the article changed since the page was loaded', async () => {
    const { backend, changeElsewhere } = movingServer();
    await openVersions();
    changeElsewhere();

    await confirmRestore();

    expect(await screen.findByText('The article changed while you were here. Check the current version before restoring.')).toBeInTheDocument();
    expect(address()).toBe('/projects/p-1/articles/a-1/versions');
    expect(restores(backend)).toHaveLength(1);
  });

  it('restores on the new etag once the versions were loaded again', async () => {
    const { backend, changeElsewhere } = movingServer();
    await openVersions();
    changeElsewhere();
    await confirmRestore();
    await screen.findByText(/The article changed while you were here/);

    await userEvent.click(screen.getByRole('button', { name: 'Reload versions' }));
    await confirmRestore();

    await waitFor(() => expect(address()).toBe('/projects/p-1/articles/a-1/editor'));
    expect(restores(backend).map((request) => (request.body as { base_etag: string }).base_etag)).toEqual(['etag-3', 'etag-4']);
  });
});

describe('opening the page', () => {
  it('shows a spinner while the history is fetched', async () => {
    const request: { answer?: (revisions: Revision[]) => void } = {};
    versionsBackend({ extra: { '/projects/p-1/articles/a-1/revisions': () => new Promise((resolve) => (request.answer = resolve)) } });
    openApp('/projects/p-1/articles/a-1/versions');

    await waitFor(() => expect(request.answer).toBeDefined());
    expect(screen.getByRole('status')).toHaveTextContent('Opening the version history');
    await act(async () => request.answer?.(SHORT));
    expect(await screen.findByRole('list', { name: 'Versions' })).toBeInTheDocument();
  });

  it('says the page does not exist for an article that is not there', async () => {
    backendFor(WRITER, {
      '/projects/p-9/articles/a-9/document': () => refusal(404, 'No such article.'),
      '/projects/p-9/articles/a-9/revisions': () => refusal(404, 'No such article.'),
    });
    openApp('/projects/p-9/articles/a-9/versions');

    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument();
  });

  it('says why the history could not be opened and offers to try again', async () => {
    let up = false;
    versionsBackend({ extra: { '/projects/p-1/articles/a-1/revisions': () => (up ? SHORT : refusal(500, 'Internal Server Error')) } });
    openApp('/projects/p-1/articles/a-1/versions');

    const again = await screen.findByRole('button', { name: 'Try again' });
    expect(screen.getByRole('alert')).toHaveTextContent('The version history could not be opened. Internal Server Error');
    up = true;
    await userEvent.click(again);

    expect(await screen.findByRole('list', { name: 'Versions' })).toBeInTheDocument();
  });
});
