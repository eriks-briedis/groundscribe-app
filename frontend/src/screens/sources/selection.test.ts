import { describe, expect, it } from 'vitest';

import { readingSource, source } from '@/test/sources';

import { readSelection, selectedSource, selectionSearch } from './selection';

describe('the selection in the address', () => {
  it('reads the source, the revision and the passage', () => {
    expect(readSelection('?source=s-1&rev=2&at=14')).toEqual({ sourceId: 's-1', revision: 2, at: 14 });
  });

  it('reads nothing from an empty address or from numbers that are not numbers', () => {
    expect(readSelection('')).toEqual({ sourceId: null, revision: null, at: null });
    expect(readSelection('?source=s-1&rev=two&at=-1')).toEqual({ sourceId: 's-1', revision: null, at: null });
  });

  it('writes a source, a source at a revision, and a passage of it', () => {
    expect(selectionSearch('s-1')).toBe('?source=s-1');
    expect(selectionSearch('s-1', 2)).toBe('?source=s-1&rev=2');
    expect(selectionSearch('s-1', 2, 0)).toBe('?source=s-1&rev=2&at=0');
  });
});

describe('the source that is shown', () => {
  const reading = readingSource('s-1', 'design-doc-v3.pdf');
  const ready = source({ id: 's-2' });
  const other = source({ id: 's-3' });

  it('is the one the address names', () => {
    expect(selectedSource([reading, ready, other], { sourceId: 's-3', revision: null, at: null })).toBe(other);
  });

  it('is the first one that has been read when the address names none', () => {
    expect(selectedSource([reading, ready, other], { sourceId: null, revision: null, at: null })).toBe(ready);
  });

  it('is the first one when none has been read yet, and nothing when there are none', () => {
    expect(selectedSource([reading], { sourceId: 's-9', revision: null, at: null })).toBe(reading);
    expect(selectedSource([], { sourceId: null, revision: null, at: null })).toBeNull();
  });
});
