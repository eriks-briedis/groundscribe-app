import { beforeEach, describe, expect, it } from 'vitest';

import { heldKey, legacyKey, ownKey, parseKey, keyPrefix } from './backupKeys';

beforeEach(() => {
  sessionStorage.clear();
  sessionStorage.setItem('groundscribe:tab', 'tab-a');
});

describe('the keys of the safety copies', () => {
  it('name the user, the article and the tab, in that order', () => {
    expect(ownKey('writer', 'a-1')).toBe('groundscribe:unsaved:writer:a-1:tab-a');
    expect(keyPrefix('writer', 'a-1')).toBe('groundscribe:unsaved:writer:a-1:');
  });

  it('differ between users, articles and tabs', () => {
    const keys = new Set([ownKey('writer', 'a-1'), ownKey('writer2', 'a-1'), ownKey('writer', 'a-2')]);
    sessionStorage.setItem('groundscribe:tab', 'tab-b');
    keys.add(ownKey('writer', 'a-1'));

    expect(keys.size).toBe(4);
  });

  it('are held under a key no tab will use, in the same article', () => {
    const held = heldKey('writer', 'a-1');

    expect(held).toMatch(/^groundscribe:unsaved:writer:a-1:held-[0-9a-f]{16}$/);
    expect(held).not.toBe(heldKey('writer', 'a-1'));
  });

  it('keep the key of a version 1 copy, which had the id only', () => {
    expect(legacyKey('a-1')).toBe('groundscribe:unsaved:a-1');
  });
});

describe('reading a key back', () => {
  it('gives the user and the article', () => {
    expect(parseKey(ownKey('writer', 'a-1'))).toEqual({ userId: 'writer', articleId: 'a-1' });
    expect(parseKey(heldKey('writer2', 'a-9'))).toEqual({ userId: 'writer2', articleId: 'a-9' });
  });

  it.each([
    ['a version 1 key', 'groundscribe:unsaved:a-1'],
    ['a key of something else', 'groundscribe:last-article'],
    ['a key with a part missing', 'groundscribe:unsaved:writer:a-1'],
    ['a key with a part too many', 'groundscribe:unsaved:writer:a-1:tab:more'],
  ])('gives nothing for %s', (_name, key) => {
    expect(parseKey(key)).toBeNull();
  });
});
