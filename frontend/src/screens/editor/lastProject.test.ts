import { afterEach, describe, expect, it, vi } from 'vitest';

import { forgetProject, lastProject, rememberProject } from './lastProject';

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

describe('lastProject', () => {
  it('is the project that was remembered, and nothing before one was', () => {
    expect(lastProject()).toBeNull();

    rememberProject('p-1');

    expect(lastProject()).toBe('p-1');
  });

  it('is nothing when storage cannot be read', () => {
    rememberProject('p-1');
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError');
    });

    expect(lastProject()).toBeNull();
  });
});

describe('forgetProject', () => {
  it('drops the memory of the project it is told is gone', () => {
    rememberProject('p-1');

    forgetProject('p-1');

    expect(lastProject()).toBeNull();
  });

  it('leaves the memory of another project alone', () => {
    rememberProject('p-2');

    forgetProject('p-1');

    expect(lastProject()).toBe('p-2');
  });

  it('does nothing when storage is refused', () => {
    rememberProject('p-1');
    vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError');
    });

    expect(() => forgetProject('p-1')).not.toThrow();
  });
});
