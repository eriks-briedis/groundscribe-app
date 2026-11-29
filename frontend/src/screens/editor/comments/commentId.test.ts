import { afterEach, describe, expect, it, vi } from 'vitest';

import { newCommentId } from './commentId';

describe('newCommentId', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('is a version 4 UUID in lower case, new each time', () => {
    const first = newCommentId();
    expect(first).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
    expect(newCommentId()).not.toBe(first);
  });

  it('needs no randomUUID, which a page served over plain HTTP does not have', () => {
    const real = crypto;
    vi.stubGlobal('crypto', { getRandomValues: (bytes: Uint8Array) => real.getRandomValues(bytes) });
    expect(newCommentId()).toHaveLength(36);
  });
});
