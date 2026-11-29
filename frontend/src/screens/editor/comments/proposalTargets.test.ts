import { describe, expect, it } from 'vitest';

import { proposal, rangeTarget } from '@/test/comments';

import { anchorOf, appliedText, commentNumbers, editorProposal, scopeOf } from './proposalTargets';

describe('editorProposal', () => {
  it('carries the target in the editor\'s words, and the number of the comment it answers', () => {
    expect(editorProposal(proposal({ comment_ids: ['m-2', 'm-1'] }), new Map([['m-1', 3], ['m-2', 5]]))).toEqual({
      id: 'x-1',
      number: 3,
      target: { kind: 'range', anchor: { blockId: 'intro', start: 0, end: 19, quote: 'We moved the suite.' } },
      replacement: 'The new index failed four tests.',
    });
  });

  it('has no number for a suggestion outside the selections', () => {
    expect(editorProposal(proposal({ in_scope: false }), new Map([['m-1', 1]])).number).toBeNull();
  });

  it('keeps the blocks of a target of blocks', () => {
    const target = { kind: 'blocks' as const, block_ids: ['a', 'b'], quote: 'A\n\nB' };

    expect(editorProposal(proposal({ target }), new Map([['m-1', 1]])).target).toEqual({ kind: 'blocks', blockIds: ['a', 'b'], quote: 'A\n\nB' });
  });
});

describe('the rest', () => {
  it('names the comments of a proposal that are still in the article by number', () => {
    expect(commentNumbers(proposal({ comment_ids: ['m-1', 'gone', 'm-2'] }), new Map([['m-1', 1], ['m-2', 2]]))).toEqual([1, 2]);
  });

  it('reads a range as an anchor', () => {
    expect(anchorOf(rangeTarget({ block_id: 'b', start: 2, end: 5, quote: 'abc' }) as Parameters<typeof anchorOf>[0])).toEqual({ blockId: 'b', start: 2, end: 5, quote: 'abc' });
  });

  it('says what an applied edit must still read as: inline text for a range, blocks for blocks', () => {
    expect(appliedText(proposal({ replacement: 'Some **bold** text.' }))).toBe('Some bold text.');
    expect(appliedText(proposal({ target: { kind: 'blocks', block_ids: ['a'], quote: 'x' }, replacement: 'One.\n\nTwo.' }))).toBe('One.\n\nTwo.');
  });

  it('takes the scope of a comment from its target', () => {
    expect(scopeOf(rangeTarget())).toEqual({ kind: 'range' });
    expect(scopeOf({ kind: 'blocks', block_ids: ['a'], quote: 'x' })).toEqual({ kind: 'blocks', blockIds: ['a'] });
  });
});
