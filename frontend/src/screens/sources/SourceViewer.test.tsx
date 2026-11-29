import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { Segment } from '@/api/sources';
import { address } from '@/test/app';
import { refusal } from '@/test/backend';
import { detailOf, linePassage, pagedSegments, passages, readingSource, source, sourceRevision } from '@/test/sources';
import { openSources, sourcesBackend } from '@/test/sourcesScreen';

beforeEach(() => {
  localStorage.clear();
  window.history.replaceState(null, '', '/');
  Element.prototype.scrollIntoView = vi.fn();
});

afterEach(() => vi.unstubAllGlobals());

const NOTES = source({ id: 's-1', name: 'eval-run-notes.md' });
const viewer = () => within(screen.getByLabelText('Text of the selected source'));

/** The server for one source whose revision 1 holds `all`, with its detail. */
function serving(all: readonly Segment[], current = NOTES) {
  return sourcesBackend([current], {
    '/projects/p-1/sources/s-1': detailOf(current),
    '/projects/p-1/sources/s-1/revisions/1/segments': pagedSegments(all),
  });
}

describe('the text of a source', () => {
  it('shows the first source that was read, with its name, its revision and what the passages keep', async () => {
    serving(passages(3));
    await openSources();

    expect(await viewer().findByText('Passage 0.')).toBeInTheDocument();
    expect(viewer().getByText('eval-run-notes.md')).toBeInTheDocument();
    expect(viewer().getByText(/Original text, revision 1\./)).toBeInTheDocument();
    expect(viewer().getByText('Every passage keeps its location: file, revision, and line, page or cell.')).toBeInTheDocument();
    expect(viewer().queryByRole('combobox')).not.toBeInTheDocument();
    expect(screen.queryByText(/passages? changed/)).not.toBeInTheDocument();
  });

  it('shows lines by number, a range of lines as a range, and headings in bold', async () => {
    serving([
      { ...linePassage(0, '## Run on the new index', 12), kind: 'heading' },
      linePassage(1, 'Suite: retrieval-v2. 6 of 10 tests passed.', 14, 15),
    ]);
    await openSources();

    expect(await viewer().findByText('12')).toBeInTheDocument();
    expect(viewer().getByText('14–15')).toBeInTheDocument();
    expect(viewer().getByText('## Run on the new index')).toHaveClass('passage__text--heading');
    expect(viewer().getByText('Suite: retrieval-v2. 6 of 10 tests passed.')).toHaveClass('passage__text--fixed');
  });

  it('shows pages as p. 3 and sets their text as prose', async () => {
    serving(
      [{ ordinal: 0, kind: 'paragraph', text: 'The index is rebuilt nightly.', locator: { page: 3, paragraph: 2 }, char_start: 0, char_end: 29 }],
      source({ revision: sourceRevision({ locator_kind: 'page' }) }),
    );
    await openSources();

    expect(await viewer().findByText('p. 3')).toBeInTheDocument();
    expect(viewer().getByText('The index is rebuilt nightly.')).not.toHaveClass('passage__text--fixed');
  });

  it('shows paragraphs as ¶ 7', async () => {
    serving(
      [{ ordinal: 0, kind: 'paragraph', text: 'Overlap helps.', locator: { paragraph: 7 }, char_start: 0, char_end: 14 }],
      source({ revision: sourceRevision({ locator_kind: 'paragraph' }) }),
    );
    await openSources();

    expect(await viewer().findByText('¶ 7')).toBeInTheDocument();
  });

  it('shows the header row of a table as header and the others by number, in fixed-width type', async () => {
    const columns = ['suite', 'passed'];
    serving(
      [
        { ordinal: 0, kind: 'row', text: 'suite,passed', locator: { row: 0, columns }, char_start: 0, char_end: 12 },
        { ordinal: 1, kind: 'row', text: 'retrieval-v2,6', locator: { row: 5, columns }, char_start: 13, char_end: 27 },
      ],
      source({ revision: sourceRevision({ locator_kind: 'row' }) }),
    );
    await openSources();

    expect(await viewer().findByText('header')).toBeInTheDocument();
    expect(viewer().getByText('row 5')).toBeInTheDocument();
    expect(viewer().getByText('retrieval-v2,6')).toHaveClass('passage__text--fixed');
  });

  it('loads a page of 200 passages and the next page on request, with no infinite scroll', async () => {
    const backend = serving(passages(250));
    await openSources();

    expect(await viewer().findByText('Passage 199.')).toBeInTheDocument();
    expect(viewer().queryByText('Passage 200.')).not.toBeInTheDocument();
    const first = backend.requests.find((request) => request.path.endsWith('/segments'));
    expect(first?.query.get('limit')).toBe('200');

    await userEvent.click(viewer().getByRole('button', { name: 'Show more' }));

    expect(await viewer().findByText('Passage 249.')).toBeInTheDocument();
    expect(viewer().getByText('Passage 0.')).toBeInTheDocument();
    expect(viewer().queryByRole('button', { name: 'Show more' })).not.toBeInTheDocument();
    const next = backend.requests.filter((request) => request.path.endsWith('/segments')).at(-1);
    expect(next?.query.get('offset')).toBe('200');
  });

  it('offers no more when everything is shown', async () => {
    serving(passages(5));
    await openSources();

    await viewer().findByText('Passage 4.');
    expect(viewer().queryByRole('button', { name: 'Show more' })).not.toBeInTheDocument();
  });

  it('says why the text could not be loaded and tries again on request', async () => {
    let up = false;
    sourcesBackend([NOTES], {
      '/projects/p-1/sources/s-1': detailOf(NOTES),
      '/projects/p-1/sources/s-1/revisions/1/segments': () => (up ? { total: 1, segments: passages(1) } : refusal(500, 'Internal Server Error')),
    });
    await openSources();

    expect(await viewer().findByText('Internal Server Error')).toBeInTheDocument();
    up = true;
    await userEvent.click(viewer().getByRole('button', { name: 'Try again' }));

    expect(await viewer().findByText('Passage 0.')).toBeInTheDocument();
  });

  it('shows the source that was clicked', async () => {
    const results = source({ id: 's-2', name: 'retrieval-results.csv' });
    sourcesBackend([NOTES, results], {
      '/projects/p-1/sources/s-1': detailOf(NOTES),
      '/projects/p-1/sources/s-1/revisions/1/segments': pagedSegments(passages(1)),
      '/projects/p-1/sources/s-2': detailOf(results),
      '/projects/p-1/sources/s-2/revisions/1/segments': pagedSegments([linePassage(0, 'Failed: Q3, Q5, Q8, Q9.', 2)]),
    });
    await openSources();
    await viewer().findByText('Passage 0.');

    await userEvent.click(screen.getByRole('button', { name: 'retrieval-results.csv' }));

    expect(await viewer().findByText('Failed: Q3, Q5, Q8, Q9.')).toBeInTheDocument();
    expect(viewer().getByText('retrieval-results.csv')).toBeInTheDocument();
  });
});

describe('where a source came from', () => {
  const imported = source({
    origin: 'docs/eval-notes.md',
    revision: sourceRevision({
      origin_revision: '9f2c1ab',
      origin_author: 'Dana Example',
      origin_recorded_at: '2026-03-04T12:00:00Z',
    }),
  });

  it('says where it came from, with the revision label, the author and when it was recorded', async () => {
    serving(passages(1), imported);
    await openSources();

    await viewer().findByText('Passage 0.');
    const origin = viewer().getByText('From').closest('dl') as HTMLElement;
    expect(within(origin).getByText('From').nextSibling).toHaveTextContent('docs/eval-notes.md');
    expect(within(origin).getByText('Revision').nextSibling).toHaveTextContent('9f2c1ab');
    expect(within(origin).getByText('Author').nextSibling).toHaveTextContent('Dana Example');
    const recorded = within(origin).getByText('Recorded').nextSibling as HTMLElement;
    expect(within(recorded).getByRole('time')).toHaveAttribute('datetime', '2026-03-04T12:00:00Z');
  });

  it('shows the origin as plain text, never as a link', async () => {
    const link = source({ origin: 'https://example.com/results' });
    serving(passages(1), link);
    await openSources();

    expect(await viewer().findByText('https://example.com/results')).toBeInTheDocument();
    expect(viewer().queryByRole('link')).not.toBeInTheDocument();
  });

  it('shows only what is known about the original', async () => {
    serving(passages(1), source({ origin: 'docs/eval-notes.md' }));
    await openSources();

    await viewer().findByText('docs/eval-notes.md');
    expect(viewer().getByText('From')).toBeInTheDocument();
    expect(viewer().queryByText('Revision')).not.toBeInTheDocument();
    expect(viewer().queryByText('Author')).not.toBeInTheDocument();
    expect(viewer().queryByText('Recorded')).not.toBeInTheDocument();
  });

  it('shows nothing for a source added in the web app', async () => {
    serving(passages(1));
    await openSources();

    await viewer().findByText('Passage 0.');
    expect(viewer().queryByText('From')).not.toBeInTheDocument();
  });

  it('shows the details of the revision that is open', async () => {
    const current = source({ origin: 'docs/eval-notes.md', revision: sourceRevision({ ordinal: 2, origin_revision: 'second' }) });
    sourcesBackend([current], {
      '/projects/p-1/sources/s-1': detailOf(current, sourceRevision({ ordinal: 1, origin_revision: 'first' })),
      '/projects/p-1/sources/s-1/revisions/2/segments': pagedSegments(passages(1)),
      '/projects/p-1/sources/s-1/revisions/2/changes': { previous_ordinal: 1, added: [], removed_count: 0 },
      '/projects/p-1/sources/s-1/revisions/1/segments': pagedSegments(passages(1, 100)),
    });
    await openSources();
    await viewer().findByText('second');

    await userEvent.selectOptions(viewer().getByRole('combobox', { name: 'Revision' }), 'Revision 1');

    expect(await viewer().findByText('first')).toBeInTheDocument();
    expect(viewer().queryByText('second')).not.toBeInTheDocument();
  });
});

describe('a source that has no text to show', () => {
  it('says why a file was not read and that the original can be downloaded', async () => {
    const unreadable = source({
      id: 's-4',
      name: 'whiteboard-photo.png',
      revision: sourceRevision({ status: 'unreadable', status_detail: 'Images are kept but not read.' }),
    });
    sourcesBackend([unreadable], { '/projects/p-1/sources/s-4': detailOf(unreadable) });
    await openSources('?source=s-4');

    expect(await viewer().findByText('Images are kept but not read.')).toBeInTheDocument();
    expect(viewer().getByText('The original is kept. You can download it.')).toBeInTheDocument();
  });

  it('shows a spinner while the file is being read', async () => {
    const reading = readingSource('s-3', 'design-doc-v3.pdf');
    sourcesBackend([reading], { '/projects/p-1/sources/s-3': detailOf(reading) });
    await openSources();

    expect(await viewer().findByText('Reading this file…')).toBeInTheDocument();
  });
});

describe('a source that was replaced', () => {
  const current = source({ revision: sourceRevision({ ordinal: 2, segment_count: 4 }) });
  const detail = detailOf(current, sourceRevision({ ordinal: 1 }));

  function replaced(added = [2]) {
    return sourcesBackend([current], {
      '/projects/p-1/sources/s-1': detail,
      '/projects/p-1/sources/s-1/revisions/2/segments': pagedSegments(passages(4)),
      '/projects/p-1/sources/s-1/revisions/2/changes': { previous_ordinal: 1, added, removed_count: 0 },
      '/projects/p-1/sources/s-1/revisions/1/segments': pagedSegments(passages(3, 100)),
    });
  }

  it('marks the passages that changed since the revision before, and says how many', async () => {
    replaced([1, 2]);
    await openSources();

    expect(await viewer().findByText('2 passages changed in this revision.')).toBeInTheDocument();
    expect(viewer().getByText('Passage 1.').closest('li')).toHaveClass('passage--changed');
    expect(viewer().getByText('Passage 2.').closest('li')).toHaveClass('passage--changed');
    expect(viewer().getByText('Passage 0.').closest('li')).not.toHaveClass('passage--changed');
    expect(viewer().getByText('Passage 3.').closest('li')).not.toHaveClass('passage--changed');
  });

  it('says one passage changed in the singular', async () => {
    replaced([2]);
    await openSources();

    expect(await viewer().findByText('1 passage changed in this revision.')).toBeInTheDocument();
  });

  it('shows no marks when the comparison cannot be made', async () => {
    sourcesBackend([current], {
      '/projects/p-1/sources/s-1': detail,
      '/projects/p-1/sources/s-1/revisions/2/segments': pagedSegments(passages(2)),
      '/projects/p-1/sources/s-1/revisions/2/changes': () => refusal(409, 'This revision has not been read.'),
    });
    await openSources();

    await viewer().findByText('Passage 1.');
    expect(screen.queryByText(/changed in this revision/)).not.toBeInTheDocument();
  });

  it('offers the earlier revisions, with the current one marked, and how often the file was replaced', async () => {
    replaced();
    await openSources();

    const select = await viewer().findByRole('combobox', { name: 'Revision' });
    expect(within(select).getAllByRole('option').map((option) => option.textContent)).toEqual(['Revision 2 (current)', 'Revision 1']);
    expect(select).toHaveValue('2');
    expect(viewer().getByText('Replaced once since upload; earlier revisions are kept.')).toBeInTheDocument();
  });

  it('says how often a file was replaced when it was replaced more than once', async () => {
    const third = source({ revision: sourceRevision({ ordinal: 3 }) });
    sourcesBackend([third], {
      '/projects/p-1/sources/s-1': detailOf(third, sourceRevision({ ordinal: 2 }), sourceRevision({ ordinal: 1 })),
      '/projects/p-1/sources/s-1/revisions/3/segments': pagedSegments(passages(1)),
      '/projects/p-1/sources/s-1/revisions/3/changes': { previous_ordinal: 2, added: [], removed_count: 0 },
    });
    await openSources();

    expect(await viewer().findByText('Replaced 2 times since upload; earlier revisions are kept.')).toBeInTheDocument();
  });

  it('shows an earlier revision when it is chosen, without marks, and keeps the choice in the address', async () => {
    replaced();
    await openSources();
    await viewer().findByText('Passage 0.');

    await userEvent.selectOptions(viewer().getByRole('combobox', { name: 'Revision' }), 'Revision 1');

    expect(await viewer().findByText('Passage 100.')).toBeInTheDocument();
    expect(address()).toBe('/projects/p-1/sources?source=s-1&rev=1');
    expect(viewer().getByText(/Original text, revision 1\./)).toBeInTheDocument();
    expect(screen.queryByText(/changed in this revision/)).not.toBeInTheDocument();
  });

  it('opens at the revision, the source and the passage a link names, marked and scrolled to', async () => {
    const backend = sourcesBackend([current], {
      '/projects/p-1/sources/s-1': detail,
      '/projects/p-1/sources/s-1/revisions/2/segments': pagedSegments(passages(500)),
      '/projects/p-1/sources/s-1/revisions/2/changes': { previous_ordinal: 1, added: [], removed_count: 0 },
      '/projects/p-1/sources/s-1/revisions/1/segments': pagedSegments(passages(3)),
    });
    await openSources('?source=s-1&rev=2&at=305');

    const target = (await viewer().findByText('Passage 305.')).closest('li');
    expect(target).toHaveAttribute('aria-current', 'true');
    expect(target).toHaveClass('passage--current');
    expect(viewer().queryByText('Passage 0.')).not.toBeInTheDocument();
    await waitFor(() => expect(Element.prototype.scrollIntoView).toHaveBeenCalled());
    const read = backend.requests.find((request) => request.path.endsWith('/revisions/2/segments'));
    expect(read?.query.get('around')).toBe('305');
  });

  it('offers to show the passages before one a link names, a page at a time, until the first', async () => {
    const backend = sourcesBackend([current], {
      '/projects/p-1/sources/s-1': detail,
      '/projects/p-1/sources/s-1/revisions/2/segments': pagedSegments(passages(500)),
      '/projects/p-1/sources/s-1/revisions/2/changes': { previous_ordinal: 1, added: [], removed_count: 0 },
    });
    await openSources('?source=s-1&rev=2&at=305');
    await viewer().findByText('Passage 305.');
    const reads = () => backend.requests.filter((request) => request.path.endsWith('/revisions/2/segments'));

    await userEvent.click(viewer().getByRole('button', { name: 'Show earlier' }));

    expect(await viewer().findByText('Passage 5.')).toBeInTheDocument();
    expect(reads().at(-1)?.query.get('offset')).toBe('5');
    expect(reads().at(-1)?.query.get('limit')).toBe('200');
    const order = viewer().getAllByRole('listitem').map((item) => item.textContent ?? '');
    expect(order.findIndex((text) => text.includes('Passage 5.'))).toBeLessThan(order.findIndex((text) => text.includes('Passage 305.')));

    await userEvent.click(viewer().getByRole('button', { name: 'Show earlier' }));

    expect(await viewer().findByText('Passage 0.')).toBeInTheDocument();
    expect(reads().at(-1)?.query.get('offset')).toBe('0');
    expect(reads().at(-1)?.query.get('limit')).toBe('5');
    expect(viewer().queryByRole('button', { name: 'Show earlier' })).not.toBeInTheDocument();
    expect(viewer().getByRole('button', { name: 'Show more' })).toBeInTheDocument();
  });

  it('offers nothing earlier when the text starts at the first passage', async () => {
    serving(passages(300));
    await openSources();

    await viewer().findByText('Passage 0.');
    expect(viewer().queryByRole('button', { name: 'Show earlier' })).not.toBeInTheDocument();
  });

  it('opens an earlier revision from a link', async () => {
    replaced();
    await openSources('?source=s-1&rev=1');

    expect(await viewer().findByText('Passage 100.')).toBeInTheDocument();
    expect(viewer().getByRole('combobox', { name: 'Revision' })).toHaveValue('1');
  });

  it('says so when a link names a revision the source does not have', async () => {
    replaced();
    await openSources('?source=s-1&rev=9');

    expect(await viewer().findByText('This revision could not be found.')).toBeInTheDocument();
  });
});
