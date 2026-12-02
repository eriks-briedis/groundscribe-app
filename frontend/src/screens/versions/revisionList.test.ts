import { describe, expect, it } from 'vitest';

import type { Revision } from '@/api/articles';
import { revision } from '@/test/projects';

import { describeRevision, listEntries, selectedRevision } from './revisionList';

/** Newest first, as the server lists them; only the newest is the current one. */
function history(...kinds: Partial<Revision>[]): Revision[] {
  return kinds.map((overrides, index) =>
    revision(kinds.length - index, { kind: 'autosave', is_head: index === 0, ...overrides }),
  );
}

const ordinals = (entries: ReturnType<typeof listEntries>) =>
  entries.map((entry) => (entry.type === 'revision' ? entry.revision.ordinal : entry.revisions.map((r) => r.ordinal)));

describe('describeRevision', () => {
  it.each([
    ['created', 'Article created'],
    ['autosave', 'Autosaved'],
    ['saved', 'Saved by you'],
    ['restored', 'Restored an earlier version'],
    ['model_draft', 'Draft written by the model'],
    ['model_edit', 'Edits by the model'],
  ] as const)('calls a %s revision "%s"', (kind, headline) => {
    expect(describeRevision({ kind, summary: null })).toEqual({ headline, note: null });
  });

  it('puts the summary of any revision under its headline', () => {
    expect(describeRevision({ kind: 'saved', summary: 'Rewrote the opening' })).toEqual({
      headline: 'Saved by you',
      note: 'Rewrote the opening',
    });
  });

  it('lets the summary of a restore stand in for its headline, so it is not said twice', () => {
    expect(describeRevision({ kind: 'restored', summary: 'Restored revision 4' })).toEqual({
      headline: 'Restored revision 4',
      note: null,
    });
  });

  it('does not say it twice when the summary is the headline', () => {
    expect(describeRevision({ kind: 'created', summary: 'Article created' })).toEqual({
      headline: 'Article created',
      note: null,
    });
  });

  it('calls a first version stored as "Project created" by the same headline, without saying it twice', () => {
    expect(describeRevision({ kind: 'created', summary: 'Project created' })).toEqual({
      headline: 'Article created',
      note: null,
    });
  });

  it('keeps what a copy says of where it came from', () => {
    expect(describeRevision({ kind: 'created', summary: 'Copied from Notes' })).toEqual({
      headline: 'Article created',
      note: 'Copied from Notes',
    });
  });

  it('treats an empty summary as none', () => {
    expect(describeRevision({ kind: 'saved', summary: '' }).note).toBeNull();
  });
});

describe('listEntries', () => {
  it('folds consecutive autosaves into one entry, keeping every other kind', () => {
    const revisions = history({ kind: 'saved' }, { kind: 'autosave' }, { kind: 'autosave' }, { kind: 'saved' }, { kind: 'created' });

    expect(ordinals(listEntries(revisions, 5, new Set()))).toEqual([5, [4, 3], 2, 1]);
  });

  it('keeps the current revision even when it is an autosave', () => {
    const revisions = history({ kind: 'autosave' }, { kind: 'autosave' }, { kind: 'created' });

    expect(ordinals(listEntries(revisions, 3, new Set()))).toEqual([3, [2], 1]);
  });

  it('keeps a named autosave, and splits a run around it', () => {
    const revisions = history({ kind: 'saved' }, { kind: 'autosave' }, { name: 'First draft' }, { kind: 'autosave' }, { kind: 'created' });

    expect(ordinals(listEntries(revisions, 5, new Set()))).toEqual([5, [4], 3, [2], 1]);
  });

  it('keeps the selected autosave, and splits a run around it', () => {
    const revisions = history({ kind: 'saved' }, { kind: 'autosave' }, { kind: 'autosave' }, { kind: 'autosave' }, { kind: 'created' });

    expect(ordinals(listEntries(revisions, 3, new Set()))).toEqual([5, [4], 3, [2], 1]);
  });

  it('keeps the autosaves the person has asked to see', () => {
    const revisions = history({ kind: 'saved' }, { kind: 'autosave' }, { kind: 'autosave' }, { kind: 'created' });

    expect(ordinals(listEntries(revisions, 4, new Set([3, 2])))).toEqual([4, 3, 2, 1]);
  });

  it('has nothing to fold in a history without autosaves', () => {
    const revisions = history({ kind: 'saved' }, { kind: 'created' });

    expect(ordinals(listEntries(revisions, 2, new Set()))).toEqual([2, 1]);
  });
});

describe('selectedRevision', () => {
  const revisions = history({}, {}, {}, {});

  it('is the revision the address asks for', () => {
    expect(selectedRevision(revisions, '?rev=2')?.ordinal).toBe(2);
    expect(selectedRevision(revisions, '?rev=4')?.is_head).toBe(true);
  });

  it.each(['', '?rev=', '?rev=abc', '?rev=99', '?rev=0', '?other=2'])('falls back to the default for %j', (search) => {
    expect(selectedRevision(revisions, search)?.ordinal).toBe(3);
  });

  it('is the current revision when it is the only one', () => {
    expect(selectedRevision(history({}), '')?.ordinal).toBe(1);
  });

  it('is nothing in an empty history', () => {
    expect(selectedRevision([], '?rev=1')).toBeNull();
  });
});
