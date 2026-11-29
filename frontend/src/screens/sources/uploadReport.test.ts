import { describe, expect, it } from 'vitest';

import { describeBatch } from './uploadReport';

describe('the report of a run of files', () => {
  it('says nothing while files are still on their way', () => {
    expect(describeBatch({ total: 3, added: 1 }, 1)).toBeNull();
    expect(describeBatch(null, 0)).toBeNull();
  });

  it('counts the files that were added', () => {
    expect(describeBatch({ total: 3, added: 3 }, 0)).toBe('Added 3 files.');
    expect(describeBatch({ total: 1, added: 1 }, 0)).toBe('Added 1 file.');
  });

  it('counts the files that arrived and the files that did not', () => {
    expect(describeBatch({ total: 3, added: 2 }, 1)).toBe('Added 2 files. 1 could not be added.');
  });

  it('says so when nothing arrived', () => {
    expect(describeBatch({ total: 2, added: 0 }, 2)).toBe('No files added. 2 could not be added.');
  });
});
