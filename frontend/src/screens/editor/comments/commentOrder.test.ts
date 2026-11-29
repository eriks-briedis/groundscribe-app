import { describe, expect, it } from 'vitest';

import { comment, doc, paragraph, text } from '@/editor/testing';

import { commentsInDocumentOrder } from './commentOrder';

describe('commentsInDocumentOrder', () => {
  it('lists each comment once, in the order its text is read', () => {
    const document = doc(
      paragraph('a', text('One ', comment('m-2')), text('two', comment('m-2'), comment('m-1'))),
      { type: 'bulletList', content: [{ type: 'listItem', content: [paragraph('b', text('three', comment('m-3')))] }] },
      paragraph('c', text('four', comment('m-1'))),
    );

    expect(commentsInDocumentOrder(document)).toEqual(['m-2', 'm-1', 'm-3']);
  });

  it('ignores claims and other marks', () => {
    expect(commentsInDocumentOrder(doc(paragraph('a', text('x', { type: 'claim', attrs: { claimId: 'c-1' } }, { type: 'bold' }))))).toEqual([]);
  });

  it('finds nothing in an empty article', () => {
    expect(commentsInDocumentOrder(doc({ type: 'paragraph' }))).toEqual([]);
  });
});
