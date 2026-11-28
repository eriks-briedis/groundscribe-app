import { afterEach, describe, expect, it, vi } from 'vitest';

import { rememberProject } from './lastProject';

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe('rememberProject', () => {
  it('keeps the id of the project that was opened', () => {
    rememberProject('p-1');
    rememberProject('p-2');

    expect(localStorage.getItem('groundscribe:last-project')).toBe('p-2');
  });

  it('does nothing when storage is refused', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError');
    });

    expect(() => rememberProject('p-1')).not.toThrow();
  });
});
