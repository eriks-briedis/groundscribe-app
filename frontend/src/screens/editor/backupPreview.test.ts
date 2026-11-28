import { describe, expect, it } from 'vitest';

import { article } from '@/test/projects';

import { previewOf } from './backupPreview';

const doc = (...blocks: object[]) => ({ type: 'doc', content: blocks });
const paragraph = (text: string) => ({ type: 'paragraph', attrs: { id: 'p' }, content: [{ type: 'text', text }] });

describe('previewOf', () => {
  it('starts with the text of the blocks in order, and counts the words', () => {
    expect(previewOf(article('Chunk overlap', 'Overlap helps.'))).toEqual({ start: 'Chunk overlap Overlap helps.', words: 4 });
  });

  it('cuts the start after 80 characters', () => {
    const preview = previewOf(doc(paragraph('a'.repeat(100))));

    expect(preview.start).toBe(`${'a'.repeat(80)}…`);
    expect(preview.words).toBe(1);
  });

  it('keeps a text of exactly 80 characters whole', () => {
    expect(previewOf(doc(paragraph('b'.repeat(80)))).start).toBe('b'.repeat(80));
  });

  it('joins the pieces of formatted text, and reaches into quotations and lists', () => {
    const quoted = {
      type: 'blockquote',
      content: [{ type: 'paragraph', content: [{ type: 'text', text: 'Quoted ' }, { type: 'text', text: 'words', marks: [] }] }],
    };

    expect(previewOf(doc(paragraph('Intro.'), quoted))).toEqual({ start: 'Intro. Quoted words', words: 3 });
  });

  it('is empty, with no words, for an empty document', () => {
    expect(previewOf(doc())).toEqual({ start: '', words: 0 });
    expect(previewOf(doc(paragraph('  ')))).toEqual({ start: '', words: 0 });
  });
});
