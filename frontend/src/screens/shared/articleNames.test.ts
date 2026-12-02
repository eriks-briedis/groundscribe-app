import { describe, expect, it } from 'vitest';

import { distinctNames } from './articleNames';

const article = (id: string, title: string, updated_at = '2026-03-01T10:00:00Z') => ({ id, title, updated_at });

describe('the names articles are shown by', () => {
  it('is the title of an article that no other has', () => {
    const names = distinctNames([article('a-1', 'Chunk overlap'), article('a-2', 'A second look')]);

    expect([...names]).toEqual([
      ['a-1', 'Chunk overlap'],
      ['a-2', 'A second look'],
    ]);
  });

  it('tells articles of one title apart by when each was last changed', () => {
    const names = distinctNames([article('a-1', 'Untitled', '2026-03-01T10:00:00Z'), article('a-2', 'Untitled', '2026-03-02T09:30:00Z'), article('a-3', 'Chunk overlap')]);

    expect(names.get('a-1')).toMatch(/^Untitled · changed .*2026/);
    expect(names.get('a-1')).not.toBe(names.get('a-2'));
    expect(names.get('a-3')).toBe('Chunk overlap');
  });
});
