import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { article } from '@/test/projects';

import { clearBackup, hasBackup, readBackup, writeBackup } from './localBackup';

const KEY = 'groundscribe:unsaved:p-1';
const SNAPSHOT = { baseEtag: 'etag-0', document: article('Title', 'Unsaved.') };

beforeEach(() => {
  localStorage.clear();
  vi.useFakeTimers();
  vi.setSystemTime(new Date('2026-03-01T10:00:00Z'));
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe('a backup that is written and read', () => {
  it('comes back as it was written, with the time it was stored', () => {
    expect(writeBackup('p-1', SNAPSHOT)).toBe(true);

    expect(readBackup('p-1')).toEqual({ ...SNAPSHOT, storedAt: '2026-03-01T10:00:00.000Z' });
    expect(hasBackup('p-1')).toBe(true);
  });

  it('is kept under a key of its own for each project, in the documented shape', () => {
    writeBackup('p-1', SNAPSHOT);

    expect(JSON.parse(localStorage.getItem(KEY) ?? 'null')).toEqual({
      version: 1,
      baseEtag: 'etag-0',
      document: SNAPSHOT.document,
      storedAt: '2026-03-01T10:00:00.000Z',
    });
    expect(readBackup('p-2')).toBeNull();
    expect(hasBackup('p-2')).toBe(false);
  });

  it('is replaced by the next one', () => {
    writeBackup('p-1', SNAPSHOT);
    writeBackup('p-1', { baseEtag: 'etag-1', document: article('Title', 'Newer.') });

    expect(readBackup('p-1')).toMatchObject({ baseEtag: 'etag-1', document: article('Title', 'Newer.') });
  });

  it('is gone once cleared, and clearing nothing is fine', () => {
    writeBackup('p-1', SNAPSHOT);

    clearBackup('p-1');
    clearBackup('p-1');

    expect(readBackup('p-1')).toBeNull();
    expect(hasBackup('p-1')).toBe(false);
    expect(localStorage.getItem(KEY)).toBeNull();
  });
});

describe('a backup that cannot be read', () => {
  it.each([
    ['text that is not JSON', '{not json'],
    ['JSON that is not an object', '[1, 2]'],
    ['an object without a document', JSON.stringify({ version: 1, baseEtag: 'e', storedAt: '2026-03-01T10:00:00Z' })],
    ['a document that is not an object', JSON.stringify({ version: 1, baseEtag: 'e', document: 'text', storedAt: '2026-03-01T10:00:00Z' })],
    ['an etag that is not text', JSON.stringify({ version: 1, baseEtag: 4, document: {}, storedAt: '2026-03-01T10:00:00Z' })],
    ['a time that is not text', JSON.stringify({ version: 1, baseEtag: 'e', document: {}, storedAt: 7 })],
  ])('is nothing, and is removed, when it is %s', (_name, stored) => {
    localStorage.setItem(KEY, stored);

    expect(readBackup('p-1')).toBeNull();
    expect(localStorage.getItem(KEY)).toBeNull();
    expect(hasBackup('p-1')).toBe(false);
  });

  it('is nothing, but is left where it is, when it was written by another version', () => {
    const other = JSON.stringify({ version: 2, baseEtag: 'e', document: {}, storedAt: '2026-03-01T10:00:00Z' });
    localStorage.setItem(KEY, other);

    expect(readBackup('p-1')).toBeNull();
    expect(hasBackup('p-1')).toBe(false);
    expect(localStorage.getItem(KEY)).toBe(other);
  });
});

describe('storage that fails', () => {
  it('reports a write the browser refused, without throwing', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError');
    });

    expect(writeBackup('p-1', SNAPSHOT)).toBe(false);
  });

  it('reads nothing, and clears nothing, without throwing, when storage is switched off', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError');
    });
    vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError');
    });

    expect(readBackup('p-1')).toBeNull();
    expect(hasBackup('p-1')).toBe(false);
    expect(() => clearBackup('p-1')).not.toThrow();
  });

  it('still returns nothing for a malformed entry that cannot be removed', () => {
    localStorage.setItem(KEY, '{not json');
    vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError');
    });

    expect(readBackup('p-1')).toBeNull();
  });

  it('reports a write as failed when there is no storage at all', () => {
    vi.stubGlobal('localStorage', undefined);

    expect(writeBackup('p-1', SNAPSHOT)).toBe(false);
    expect(readBackup('p-1')).toBeNull();
    vi.unstubAllGlobals();
  });
});
