import { beforeEach, describe, expect, it } from 'vitest';

import { heldKey, legacyKey, ownKey, parseKey, keyPrefix } from './backupKeys';

beforeEach(() => {
  sessionStorage.clear();
  sessionStorage.setItem('groundscribe:tab', 'tab-a');
});

describe('the keys of the safety copies', () => {
  it('name the user, the project and the tab, in that order', () => {
    expect(ownKey('writer', 'p-1')).toBe('groundscribe:unsaved:writer:p-1:tab-a');
    expect(keyPrefix('writer', 'p-1')).toBe('groundscribe:unsaved:writer:p-1:');
  });

  it('differ between users, projects and tabs', () => {
    const keys = new Set([ownKey('writer', 'p-1'), ownKey('writer2', 'p-1'), ownKey('writer', 'p-2')]);
    sessionStorage.setItem('groundscribe:tab', 'tab-b');
    keys.add(ownKey('writer', 'p-1'));

    expect(keys.size).toBe(4);
  });

  it('are held under a key no tab will use, in the same project', () => {
    const held = heldKey('writer', 'p-1');

    expect(held).toMatch(/^groundscribe:unsaved:writer:p-1:held-[0-9a-f]{16}$/);
    expect(held).not.toBe(heldKey('writer', 'p-1'));
  });

  it('keep the key of a version 1 copy, which had the project only', () => {
    expect(legacyKey('p-1')).toBe('groundscribe:unsaved:p-1');
  });
});

describe('reading a key back', () => {
  it('gives the user and the project', () => {
    expect(parseKey(ownKey('writer', 'p-1'))).toEqual({ userId: 'writer', projectId: 'p-1' });
    expect(parseKey(heldKey('writer2', 'p-9'))).toEqual({ userId: 'writer2', projectId: 'p-9' });
  });

  it.each([
    ['a version 1 key', 'groundscribe:unsaved:p-1'],
    ['a key of something else', 'groundscribe:last-project'],
    ['a key with a part missing', 'groundscribe:unsaved:writer:p-1'],
    ['a key with a part too many', 'groundscribe:unsaved:writer:p-1:tab:more'],
  ])('gives nothing for %s', (_name, key) => {
    expect(parseKey(key)).toBeNull();
  });
});
