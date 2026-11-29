import { describe, expect, it } from 'vitest';

import { stash, take } from './pendingUploads';

const file = (name: string) => new File(['text'], name);

describe('files waiting for a project', () => {
  it('hands over the files that were stashed, in order', () => {
    const files = [file('eval-run-notes.md'), file('retrieval-results.csv')];
    stash('p-1', files);

    expect(take('p-1')).toEqual(files);
  });

  it('hands them over only once', () => {
    stash('p-1', [file('eval-run-notes.md')]);
    take('p-1');

    expect(take('p-1')).toEqual([]);
  });

  it('keeps the files of each project apart', () => {
    stash('p-1', [file('a.md')]);
    stash('p-2', [file('b.md')]);

    expect(take('p-2').map((entry) => entry.name)).toEqual(['b.md']);
    expect(take('p-1').map((entry) => entry.name)).toEqual(['a.md']);
  });

  it('gives nothing for a project with nothing waiting', () => {
    expect(take('p-unknown')).toEqual([]);
  });
});
