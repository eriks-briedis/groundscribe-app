import { afterEach, describe, expect, it, vi } from 'vitest';

import { forgetArticle, lastArticle, rememberArticle } from './lastArticle';

const FIRST = { projectId: 'p-1', articleId: 'a-1' };
const SECOND = { projectId: 'p-1', articleId: 'a-2' };

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe('rememberArticle', () => {
  it('keeps the project and the id of the article that was opened', () => {
    rememberArticle(FIRST);
    rememberArticle(SECOND);

    expect(localStorage.getItem('groundscribe:last-article')).toBe('p-1/a-2');
  });

  it('puts away what the start address kept before a project held several articles', () => {
    localStorage.setItem('groundscribe:last-project', 'p-1');

    rememberArticle(FIRST);

    expect(localStorage.getItem('groundscribe:last-project')).toBeNull();
  });

  it('does nothing when storage is refused', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError');
    });

    expect(() => rememberArticle(FIRST)).not.toThrow();
  });
});

describe('lastArticle', () => {
  it('is the article that was remembered, and nothing before one was', () => {
    expect(lastArticle()).toBeNull();

    rememberArticle(FIRST);

    expect(lastArticle()).toEqual(FIRST);
  });

  it('is the one article of the project that an earlier visit remembered, which has the project\'s id', () => {
    localStorage.setItem('groundscribe:last-project', 'p-old');

    expect(lastArticle()).toEqual({ projectId: 'p-old', articleId: 'p-old' });
  });

  it('prefers what was remembered since', () => {
    localStorage.setItem('groundscribe:last-project', 'p-old');
    localStorage.setItem('groundscribe:last-article', 'p-1/a-1');

    expect(lastArticle()).toEqual(FIRST);
  });

  it.each(['p-1', 'p-1/', '/a-1', 'p-1/a-1/more'])('does not make an article of %s', (stored) => {
    localStorage.setItem('groundscribe:last-article', stored);

    expect(lastArticle()).toBeNull();
  });

  it('is nothing when storage cannot be read', () => {
    rememberArticle(FIRST);
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError');
    });

    expect(lastArticle()).toBeNull();
  });
});

describe('forgetArticle', () => {
  it('drops the memory of the article it is told is gone', () => {
    rememberArticle(FIRST);

    forgetArticle(FIRST);

    expect(lastArticle()).toBeNull();
  });

  it('drops what an earlier visit remembered of the project\'s one article too', () => {
    localStorage.setItem('groundscribe:last-project', 'p-old');

    forgetArticle({ projectId: 'p-old', articleId: 'p-old' });

    expect(lastArticle()).toBeNull();
    expect(localStorage.getItem('groundscribe:last-project')).toBeNull();
  });

  it('leaves the memory of another article alone', () => {
    rememberArticle(SECOND);

    forgetArticle(FIRST);

    expect(lastArticle()).toEqual(SECOND);
  });

  it('does nothing when storage is refused', () => {
    rememberArticle(FIRST);
    vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError');
    });

    expect(() => forgetArticle(FIRST)).not.toThrow();
  });
});
