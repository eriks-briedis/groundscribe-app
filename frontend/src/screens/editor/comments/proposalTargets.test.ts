import { describe, expect, it } from 'vitest';

import { blocksTarget, proposal, rangeTarget } from '@/test/comments';

import { appliedText, commentNumbers, editorEdit, editorProposal, scopeOf } from './proposalTargets';

describe('editorProposal', () => {
  it('carries the target in the editor\'s words, and the number of the comment it answers', () => {
    expect(editorProposal(proposal({ comment_ids: ['m-2', 'm-1'] }), new Map([['m-1', 3], ['m-2', 5]]))).toEqual({
      id: 'x-1',
      number: 3,
      target: { kind: 'range', anchor: { blockId: 'intro', start: 0, end: 19, quote: 'We moved the suite.' }, code: false },
      replacement: 'The new index failed four tests.',
      commentIds: ['m-2', 'm-1'],
    });
  });

  it('has no number for a suggestion outside the selections', () => {
    expect(editorProposal(proposal({ in_scope: false }), new Map([['m-1', 1]])).number).toBeNull();
  });

  it('keeps the blocks of a target of blocks', () => {
    const target = blocksTarget({ block_ids: ['a', 'b'], quote: 'A\n\nB' });

    expect(editorProposal(proposal({ target }), new Map([['m-1', 1]])).target).toEqual({ kind: 'blocks', blockIds: ['a', 'b'], quote: 'A\n\nB', inPlace: false });
  });

  it('says whether blocks are replaced in place, and whether a range is code', () => {
    expect(editorEdit(proposal({ target: blocksTarget({ in_place: true }) })).target).toMatchObject({ kind: 'blocks', inPlace: true });
    expect(editorEdit(proposal({ target: rangeTarget({ code: true }) })).target).toMatchObject({ kind: 'range', code: true });
  });
});

describe('editorEdit', () => {
  it('names the comments of an edit within the selections, and none for a suggestion, which is found by its anchor', () => {
    expect(editorEdit(proposal({ comment_ids: ['m-1', 'm-2'] })).commentIds).toEqual(['m-1', 'm-2']);
    expect(editorEdit(proposal({ comment_ids: ['m-1'], in_scope: false })).commentIds).toEqual([]);
  });
});

describe('the rest', () => {
  it('names the comments of a proposal that are still in the article by number', () => {
    expect(commentNumbers(proposal({ comment_ids: ['m-1', 'gone', 'm-2'] }), new Map([['m-1', 1], ['m-2', 2]]))).toEqual([1, 2]);
  });

  it('says what an applied edit must still read as: inline text for a range, blocks for blocks', () => {
    expect(appliedText(proposal({ replacement: 'Some **bold** text.' }))).toBe('Some bold text.');
    expect(appliedText(proposal({ target: blocksTarget({ block_ids: ['a'], quote: 'x' }), replacement: 'One.\n\nTwo.' }))).toBe('One.\n\nTwo.');
  });

  it('keeps the spaces at the ends of a range, which are text there', () => {
    expect(appliedText(proposal({ replacement: ' Some **bold** text. ' }))).toBe(' Some bold text. ');
  });

  it('says that an applied edit in code reads as the replacement itself', () => {
    expect(appliedText(proposal({ target: rangeTarget({ code: true }), replacement: 'a **b**\n\n# c' }))).toBe('a **b**\n\n# c');
  });

  it('takes the scope of a comment from its target', () => {
    expect(scopeOf(rangeTarget())).toEqual({ kind: 'range' });
    expect(scopeOf(blocksTarget({ block_ids: ['a'], quote: 'x' }))).toEqual({ kind: 'blocks', blockIds: ['a'], inPlace: false });
  });
});
