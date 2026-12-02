import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { article } from '@/test/projects';

import {
  clearBackup,
  clearBackupIfSaved,
  hasBackup,
  holdOwnBackup,
  listBackups,
  removeBackup,
  writeBackup,
} from './localBackup';

const KEY = 'groundscribe:unsaved:writer:a-1:tab-a';
const SNAPSHOT = { baseEtag: 'etag-0', document: article('Title', 'Unsaved.') };
const DAY = 24 * 3600 * 1000;

/** What another tab, another user or an older version of the app left in storage. */
function plant(key: string, document = SNAPSHOT.document, storedAt = '2026-03-01T09:00:00.000Z', version = 2) {
  localStorage.setItem(key, JSON.stringify({ version, baseEtag: 'etag-x', document, storedAt }));
}

const own = () => listBackups('writer', 'a-1').find((backup) => backup.own);

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  sessionStorage.setItem('groundscribe:tab', 'tab-a');
  vi.useFakeTimers();
  vi.setSystemTime(new Date('2026-03-01T10:00:00Z'));
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('the copy of this tab', () => {
  it('is written in the documented shape under a key of its own', () => {
    expect(writeBackup('writer', 'a-1', SNAPSHOT)).toBe(true);

    expect(JSON.parse(localStorage.getItem(KEY) ?? 'null')).toEqual({
      version: 2,
      baseEtag: 'etag-0',
      document: SNAPSHOT.document,
      storedAt: '2026-03-01T10:00:00.000Z',
    });
  });

  it('comes back from the list as it was written, with its key and the time it was stored', () => {
    writeBackup('writer', 'a-1', SNAPSHOT);

    expect(listBackups('writer', 'a-1')).toEqual([{ ...SNAPSHOT, key: KEY, own: true, storedAt: '2026-03-01T10:00:00.000Z' }]);
    expect(hasBackup('writer', 'a-1')).toBe(true);
  });

  it('is replaced by the next one, and only this tab\'s is touched', () => {
    plant('groundscribe:unsaved:writer:a-1:tab-b');
    writeBackup('writer', 'a-1', SNAPSHOT);
    writeBackup('writer', 'a-1', { baseEtag: 'etag-1', document: article('Title', 'Newer.') });

    expect(own()).toMatchObject({ baseEtag: 'etag-1', document: article('Title', 'Newer.') });
    expect(localStorage.getItem('groundscribe:unsaved:writer:a-1:tab-b')).not.toBeNull();
    expect(listBackups('writer', 'a-1')).toHaveLength(2);
  });

  it('is gone once cleared, clearing nothing is fine, and another tab\'s copy stays', () => {
    plant('groundscribe:unsaved:writer:a-1:tab-b');
    writeBackup('writer', 'a-1', SNAPSHOT);

    clearBackup('writer', 'a-1');
    clearBackup('writer', 'a-1');

    expect(localStorage.getItem(KEY)).toBeNull();
    expect(own()).toBeUndefined();
    expect(listBackups('writer', 'a-1')).toHaveLength(1);
  });
});

describe('the copies of a user and an article', () => {
  it('are listed from every tab, newest first', () => {
    plant('groundscribe:unsaved:writer:a-1:tab-b', article('Title', 'Middle.'), '2026-03-01T08:00:00.000Z');
    plant('groundscribe:unsaved:writer:a-1:held-1', article('Title', 'Oldest.'), '2026-02-28T08:00:00.000Z');
    plant('groundscribe:unsaved:writer:a-1:tab-c', article('Title', 'Newest.'), '2026-03-01T09:30:00.000Z');

    const listed = listBackups('writer', 'a-1');

    expect(listed.map((backup) => backup.key)).toEqual([
      'groundscribe:unsaved:writer:a-1:tab-c',
      'groundscribe:unsaved:writer:a-1:tab-b',
      'groundscribe:unsaved:writer:a-1:held-1',
    ]);
    expect(listed.map((backup) => backup.own)).toEqual([false, false, false]);
  });

  it('are the user\'s only, and the article\'s only', () => {
    plant('groundscribe:unsaved:writer2:a-1:tab-b');
    plant('groundscribe:unsaved:writer:a-2:tab-b');
    plant('groundscribe:unsaved:writer:a-10:tab-b');

    expect(listBackups('writer', 'a-1')).toEqual([]);
    expect(hasBackup('writer', 'a-1')).toBe(false);
    expect(hasBackup('writer2', 'a-1')).toBe(true);
  });

  it('exist for the user when any tab has one', () => {
    plant('groundscribe:unsaved:writer:a-1:tab-b');

    expect(hasBackup('writer', 'a-1')).toBe(true);
    expect(own()).toBeUndefined();
  });

  it('can be removed by key, which touches nothing else', () => {
    plant('groundscribe:unsaved:writer:a-1:tab-b');
    plant('groundscribe:unsaved:writer:a-1:tab-c');

    removeBackup('groundscribe:unsaved:writer:a-1:tab-b');

    expect(listBackups('writer', 'a-1').map((backup) => backup.key)).toEqual(['groundscribe:unsaved:writer:a-1:tab-c']);
  });
});

describe('a copy kept before a project held several articles', () => {
  it('is the copy of the one article that project has, which has the project\'s id', () => {
    plant('groundscribe:unsaved:writer:p-old:tab-b', article('Title', 'Typed in the last visit.'), '2026-03-01T08:00:00.000Z');

    expect(listBackups('writer', 'p-old').map((backup) => backup.key)).toEqual(['groundscribe:unsaved:writer:p-old:tab-b']);
    expect(hasBackup('writer', 'p-old')).toBe(true);
  });

  it('is removed with the others after 30 days, whichever article is open', () => {
    const old = 'groundscribe:unsaved:writer:p-old:tab-b';
    plant(old, SNAPSHOT.document, new Date(Date.now() - 31 * DAY).toISOString());
    vi.spyOn(Storage.prototype, 'setItem').mockImplementationOnce(() => {
      throw new DOMException('full', 'QuotaExceededError');
    });

    expect(writeBackup('writer', 'a-new', SNAPSHOT)).toBe(true);

    expect(localStorage.getItem(old)).toBeNull();
  });
});

describe('a copy written by version 1', () => {
  const LEGACY = 'groundscribe:unsaved:a-1';

  it('is listed for whoever is asking, as no tab\'s, and is removed by its own key', () => {
    plant(LEGACY, article('Title', 'Old.'), '2026-02-01T09:00:00.000Z', 1);

    expect(listBackups('writer', 'a-1')).toEqual([
      { key: LEGACY, own: false, baseEtag: 'etag-x', document: article('Title', 'Old.'), storedAt: '2026-02-01T09:00:00.000Z' },
    ]);
    expect(hasBackup('writer2', 'a-1')).toBe(true);
    expect(listBackups('writer', 'a-2')).toEqual([]);

    removeBackup(LEGACY);

    expect(localStorage.getItem(LEGACY)).toBeNull();
  });

  it('is left as it was in storage when it is only read', () => {
    plant(LEGACY, article('Title', 'Old.'), '2026-02-01T09:00:00.000Z', 1);
    const before = localStorage.getItem(LEGACY);

    listBackups('writer', 'a-1');

    expect(localStorage.getItem(LEGACY)).toBe(before);
  });

  it('is listed among the others by its time', () => {
    plant(LEGACY, article('Title', 'Old.'), '2026-02-01T09:00:00.000Z', 1);
    plant('groundscribe:unsaved:writer:a-1:tab-b', article('Title', 'Newer.'), '2026-03-01T08:00:00.000Z');

    expect(listBackups('writer', 'a-1').map((backup) => backup.key)).toEqual(['groundscribe:unsaved:writer:a-1:tab-b', LEGACY]);
  });
});

describe('a copy that cannot be read', () => {
  it.each([
    ['text that is not JSON', '{not json'],
    ['JSON that is not an object', '[1, 2]'],
    ['an object without a document', JSON.stringify({ version: 2, baseEtag: 'e', storedAt: '2026-03-01T10:00:00Z' })],
    ['a document that is not an object', JSON.stringify({ version: 2, baseEtag: 'e', document: 'text', storedAt: '2026-03-01T10:00:00Z' })],
    ['an etag that is not text', JSON.stringify({ version: 2, baseEtag: 4, document: {}, storedAt: '2026-03-01T10:00:00Z' })],
    ['a time that is not text', JSON.stringify({ version: 2, baseEtag: 'e', document: {}, storedAt: 7 })],
  ])('is nothing, and is removed, when it is %s', (_name, stored) => {
    localStorage.setItem(KEY, stored);

    expect(listBackups('writer', 'a-1')).toEqual([]);
    expect(localStorage.getItem(KEY)).toBeNull();
    expect(hasBackup('writer', 'a-1')).toBe(false);
  });

  it('is nothing, but is left where it is, when it was written by a later version', () => {
    plant(KEY, SNAPSHOT.document, '2026-03-01T09:00:00.000Z', 3);
    const other = localStorage.getItem(KEY);

    expect(listBackups('writer', 'a-1')).toEqual([]);
    expect(localStorage.getItem(KEY)).toBe(other);
  });
});

describe('clearing only what was saved', () => {
  it('removes this tab\'s copy when it is the document that was saved, whatever the order of keys', () => {
    writeBackup('writer', 'a-1', SNAPSHOT);

    clearBackupIfSaved('writer', 'a-1', JSON.parse(JSON.stringify(SNAPSHOT.document, ['type', 'content', 'attrs', 'level', 'id', 'text'])));

    expect(own()).toBeUndefined();
  });

  it('keeps a copy of newer text', () => {
    writeBackup('writer', 'a-1', { baseEtag: 'etag-1', document: article('Title', 'Typed since.') });

    clearBackupIfSaved('writer', 'a-1', SNAPSHOT.document);

    expect(own()?.document).toEqual(article('Title', 'Typed since.'));
  });

  it('leaves the copy of another tab alone, and does nothing when there is none', () => {
    plant('groundscribe:unsaved:writer:a-1:tab-b', SNAPSHOT.document);

    expect(() => clearBackupIfSaved('writer', 'a-1', SNAPSHOT.document)).not.toThrow();

    expect(listBackups('writer', 'a-1')).toHaveLength(1);
  });
});

describe('holding this tab\'s copy', () => {
  it('moves it to a key no tab writes, keeping its time, so that typing cannot replace it', () => {
    writeBackup('writer', 'a-1', SNAPSHOT);
    vi.setSystemTime(new Date('2026-03-01T10:30:00Z'));

    const held = holdOwnBackup('writer', 'a-1');

    expect(held).toMatchObject({ ...SNAPSHOT, own: false, storedAt: '2026-03-01T10:00:00.000Z' });
    expect(held?.key).toMatch(/^groundscribe:unsaved:writer:a-1:held-/);
    expect(localStorage.getItem(KEY)).toBeNull();
    writeBackup('writer', 'a-1', { baseEtag: 'etag-0', document: article('Title', 'Typed after.') });
    expect(listBackups('writer', 'a-1').map((backup) => backup.document)).toEqual([
      article('Title', 'Typed after.'),
      SNAPSHOT.document,
    ]);
  });

  it('is nothing when this tab has no copy', () => {
    plant('groundscribe:unsaved:writer:a-1:tab-b');

    expect(holdOwnBackup('writer', 'a-1')).toBeNull();
    expect(listBackups('writer', 'a-1')).toHaveLength(1);
  });

  it('leaves the copy where it is when the browser refuses the new key', () => {
    writeBackup('writer', 'a-1', SNAPSHOT);
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError');
    });

    expect(holdOwnBackup('writer', 'a-1')).toMatchObject({ key: KEY, own: true });
    expect(localStorage.getItem(KEY)).not.toBeNull();
  });
});

describe('storage that is full', () => {
  /** A `setItem` that refuses until `freed` says room was made. */
  function fullUntil(freed: () => boolean) {
    const real = Storage.prototype.setItem;
    const setItem = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(function (this: Storage, key, value) {
      if (!freed()) throw new DOMException('full', 'QuotaExceededError');
      real.call(this, key, value);
    });
    return setItem;
  }

  it('makes room by removing this user\'s copies for other articles that are over 30 days old, and writes', () => {
    const old = 'groundscribe:unsaved:writer:a-9:tab-z';
    plant(old, SNAPSHOT.document, new Date(Date.now() - 31 * DAY).toISOString());
    const setItem = fullUntil(() => localStorage.getItem(old) === null);

    expect(writeBackup('writer', 'a-1', SNAPSHOT)).toBe(true);

    expect(own()).toBeDefined();
    expect(setItem).toHaveBeenCalledTimes(2);
  });

  it('keeps what must not be removed: recent copies, this article\'s, other users\' and version 1 ones', () => {
    const keep = [
      ['groundscribe:unsaved:writer:a-9:tab-z', new Date(Date.now() - 29 * DAY).toISOString()],
      ['groundscribe:unsaved:writer:a-1:tab-b', new Date(Date.now() - 90 * DAY).toISOString()],
      ['groundscribe:unsaved:writer2:a-9:tab-z', new Date(Date.now() - 90 * DAY).toISOString()],
    ] as const;
    for (const [key, storedAt] of keep) plant(key, SNAPSHOT.document, storedAt);
    plant('groundscribe:unsaved:a-9', SNAPSHOT.document, new Date(Date.now() - 90 * DAY).toISOString(), 1);
    fullUntil(() => false);

    expect(writeBackup('writer', 'a-1', SNAPSHOT)).toBe(false);

    for (const [key] of keep) expect(localStorage.getItem(key)).not.toBeNull();
    expect(localStorage.getItem('groundscribe:unsaved:a-9')).not.toBeNull();
  });

  it('reports the failure, after trying once more, when there was nothing to remove', () => {
    const setItem = fullUntil(() => false);

    expect(writeBackup('writer', 'a-1', SNAPSHOT)).toBe(false);

    expect(setItem).toHaveBeenCalledTimes(2);
  });

  it('does not make room when the first write succeeds', () => {
    const old = 'groundscribe:unsaved:writer:a-9:tab-z';
    plant(old, SNAPSHOT.document, new Date(Date.now() - 90 * DAY).toISOString());

    expect(writeBackup('writer', 'a-1', SNAPSHOT)).toBe(true);

    expect(localStorage.getItem(old)).not.toBeNull();
  });
});

describe('storage that fails', () => {
  it('reports a write the browser refused, without throwing', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError');
    });

    expect(writeBackup('writer', 'a-1', SNAPSHOT)).toBe(false);
  });

  it('reads nothing, and clears nothing, without throwing, when storage is switched off', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError');
    });
    vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError');
    });

    expect(listBackups('writer', 'a-1')).toEqual([]);
    expect(hasBackup('writer', 'a-1')).toBe(false);
    expect(() => clearBackup('writer', 'a-1')).not.toThrow();
    expect(() => clearBackupIfSaved('writer', 'a-1', SNAPSHOT.document)).not.toThrow();
    expect(() => removeBackup(KEY)).not.toThrow();
    expect(holdOwnBackup('writer', 'a-1')).toBeNull();
  });

  it('still returns nothing for a malformed entry that cannot be removed', () => {
    localStorage.setItem(KEY, '{not json');
    vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError');
    });

    expect(listBackups('writer', 'a-1')).toEqual([]);
  });

  it('reports a write as failed when there is no storage at all', () => {
    vi.stubGlobal('localStorage', undefined);

    expect(writeBackup('writer', 'a-1', SNAPSHOT)).toBe(false);
    expect(listBackups('writer', 'a-1')).toEqual([]);
    expect(hasBackup('writer', 'a-1')).toBe(false);
    expect(() => removeBackup(KEY)).not.toThrow();
  });
});
