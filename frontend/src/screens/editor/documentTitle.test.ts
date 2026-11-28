import { describe, expect, it } from 'vitest';

import { article } from '@/test/projects';

import { titleFromDocument } from './documentTitle';

const doc = (...content: object[]) => ({ type: 'doc', content });
const heading = (level: number, ...parts: string[]) => ({
  type: 'heading',
  attrs: { id: 'h', level },
  content: parts.map((text) => ({ type: 'text', text })),
});
const paragraph = (text: string) => ({ type: 'paragraph', attrs: { id: 'p' }, content: [{ type: 'text', text }] });

describe('titleFromDocument', () => {
  it('is the text of the first heading', () => {
    expect(titleFromDocument(article('Chunk overlap', 'Overlap helps.'), 'Old title')).toBe('Chunk overlap');
  });

  it('joins the pieces of a heading that has formatting', () => {
    expect(titleFromDocument(doc(heading(1, 'Chunk ', 'overlap')), 'Old title')).toBe('Chunk overlap');
  });

  it('collapses runs of white space, as the server does', () => {
    expect(titleFromDocument(doc(heading(1, '  Chunk \n  overlap ')), 'Old title')).toBe('Chunk overlap');
  });

  it('skips a heading with no text and a lower heading before it', () => {
    expect(titleFromDocument(doc(heading(2, 'Background'), heading(1, ' '), heading(1, 'Chunk overlap')), 'Old title')).toBe(
      'Chunk overlap',
    );
  });

  it('keeps the title it has when the article has no heading', () => {
    expect(titleFromDocument(doc(paragraph('Just text.')), 'Old title')).toBe('Old title');
    expect(titleFromDocument(doc(heading(2, 'Background')), 'Old title')).toBe('Old title');
  });

  it('finds a heading inside a quotation or list', () => {
    const quoted = { type: 'blockquote', content: [heading(1, 'Quoted')] };
    expect(titleFromDocument(doc(paragraph('Intro'), quoted), 'Old title')).toBe('Quoted');
  });
});
