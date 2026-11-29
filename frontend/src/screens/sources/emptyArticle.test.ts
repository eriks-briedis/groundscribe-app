import { describe, expect, it } from 'vitest';

import { article } from '@/test/projects';

import { isEmptyArticle } from './emptyArticle';

describe('an article with no words', () => {
  it('is empty when it is one empty paragraph', () => {
    expect(isEmptyArticle({ type: 'doc', content: [{ type: 'paragraph', attrs: { id: 'p-1' } }] })).toBe(true);
  });

  it('is empty when it has no content at all', () => {
    expect(isEmptyArticle({ type: 'doc' })).toBe(true);
  });

  it('is empty when its text is only spaces', () => {
    expect(isEmptyArticle(article('  ', '\n'))).toBe(true);
  });

  it('is not empty when a heading has words', () => {
    expect(isEmptyArticle({ type: 'doc', content: [{ type: 'heading', content: [{ type: 'text', text: 'Chunk overlap' }] }] })).toBe(false);
  });

  it('is not empty when words are nested in a list', () => {
    const list = {
      type: 'doc',
      content: [
        { type: 'bulletList', content: [{ type: 'listItem', content: [{ type: 'paragraph', content: [{ type: 'text', text: 'Overlap helps.' }] }] }] },
      ],
    };

    expect(isEmptyArticle(list)).toBe(false);
  });
});
