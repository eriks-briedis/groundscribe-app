import { afterEach, describe, expect, it, vi } from 'vitest';

import { handledDraft, rememberHandledDraft } from './handledDraft';

afterEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
});

describe('the draft that was dealt with', () => {
  it('is remembered for the project it belongs to', () => {
    rememberHandledDraft('p-1', 'job-1');

    expect(handledDraft('p-1')).toBe('job-1');
    expect(handledDraft('p-2')).toBeNull();
    expect(localStorage.getItem('groundscribe:draft-handled:p-1')).toBe('job-1');
  });

  it('is nothing in a browser that refuses storage', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked');
    });

    expect(() => rememberHandledDraft('p-1', 'job-1')).not.toThrow();
    expect(handledDraft('p-1')).toBeNull();
  });
});
