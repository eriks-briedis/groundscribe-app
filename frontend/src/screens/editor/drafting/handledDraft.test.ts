import { afterEach, describe, expect, it, vi } from 'vitest';

import { handledDraft, rememberHandledDraft } from './handledDraft';

afterEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
});

describe('the draft that was dealt with', () => {
  it('is remembered for the article it belongs to', () => {
    rememberHandledDraft('a-1', 'job-1');

    expect(handledDraft('a-1')).toBe('job-1');
    expect(handledDraft('a-2')).toBeNull();
    expect(localStorage.getItem('groundscribe:draft-handled:a-1')).toBe('job-1');
  });

  it('is nothing in a browser that refuses storage', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked');
    });

    expect(() => rememberHandledDraft('a-1', 'job-1')).not.toThrow();
    expect(handledDraft('a-1')).toBeNull();
  });
});
