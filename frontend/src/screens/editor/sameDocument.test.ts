import { describe, expect, it } from 'vitest';

import { article } from '@/test/projects';

import { sameDocument } from './sameDocument';

describe('sameDocument', () => {
  it('is true for the same text, whatever order the keys came in', () => {
    const first = { type: 'paragraph', attrs: { id: 'p-1', level: 1 }, content: [{ type: 'text', text: 'a' }] };
    const second = { content: [{ text: 'a', type: 'text' }], attrs: { level: 1, id: 'p-1' }, type: 'paragraph' };

    expect(sameDocument(first, second)).toBe(true);
  });

  it('is true for two copies of one article', () => {
    expect(sameDocument(article('T', 'x'), article('T', 'x'))).toBe(true);
  });

  it('is false when a letter differs', () => {
    expect(sameDocument(article('T', 'x'), article('T', 'y'))).toBe(false);
  });

  it('keeps the order of arrays', () => {
    expect(sameDocument({ content: [1, 2] }, { content: [2, 1] })).toBe(false);
  });

  it('tells a missing key from a key with another value', () => {
    expect(sameDocument({ a: 1 }, { a: 1, b: null })).toBe(false);
    expect(sameDocument({ a: 1, b: null }, { a: 1 })).toBe(false);
  });

  it('does not take text that looks like structure for structure', () => {
    expect(sameDocument({ a: '{"b":1}' }, { a: { b: 1 } })).toBe(false);
  });
});
