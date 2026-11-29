import { describe, expect, it } from 'vitest';

import { comment, commentList, lastRun, proposal } from '@/test/comments';

import { appliedInLastRun, buildCards, numberComments, outsideSuggestions, proposalsToReview } from './cards';

describe('numberComments', () => {
  it('numbers the comments marked in the article in reading order, then those whose mark is not there', () => {
    const comments = [comment({ id: 'a' }), comment({ id: 'b' }), comment({ id: 'c' }), comment({ id: 'd' })];

    expect([...numberComments(comments, ['c', 'a', 'gone'])]).toEqual([
      ['c', 1],
      ['a', 2],
      ['b', 3],
      ['d', 4],
    ]);
  });
});

describe('buildCards', () => {
  const kinds = (list: ReturnType<typeof commentList>) => buildCards(list, list.comments.map(({ id }) => id)).map(({ kind }) => kind);

  it('puts a comment waiting to be fixed, and one whose last attempt failed, apart', () => {
    expect(kinds(commentList([comment(), comment({ id: 'm-2', error: 'Failed.' })]))).toEqual(['pending', 'failed']);
  });

  it('shows a comment with an edit waiting as proposed, with that edit', () => {
    const [card] = buildCards(commentList([comment({ status: 'proposed' })], [proposal()]), ['m-1']);

    expect(card).toMatchObject({ kind: 'proposed', number: 1, marked: true, proposal: { id: 'x-1' } });
  });

  it('shows an edit that could not be placed as stale, even though the comment is pending again', () => {
    expect(kinds(commentList([comment({ error: 'The text changed.' })], [proposal({ status: 'stale' })]))).toEqual(['stale']);
  });

  it('shows an applied comment with the accepted edit, which an edit waiting for a later run does not replace', () => {
    const [card] = buildCards(commentList([comment({ status: 'applied' })], [proposal({ status: 'accepted' })]), ['m-1']);

    expect(card).toMatchObject({ kind: 'applied', proposal: { status: 'accepted' } });
  });

  it('does not take a suggestion outside the selections for the answer to a comment', () => {
    expect(kinds(commentList([comment()], [proposal({ in_scope: false })]))).toEqual(['pending']);
  });

  it('says when the text is no longer marked, and keeps the cards in the order of the article', () => {
    const list = commentList([comment({ id: 'a' }), comment({ id: 'b' })]);

    expect(buildCards(list, ['b']).map(({ comment: { id }, number, marked }) => [id, number, marked])).toEqual([
      ['b', 1, true],
      ['a', 2, false],
    ]);
  });
});

describe('the proposals by kind', () => {
  const list = commentList(
    [comment()],
    [
      proposal({ id: 'in-pending' }),
      proposal({ id: 'in-accepted', status: 'accepted' }),
      proposal({ id: 'in-accepted-old', status: 'accepted', job_id: 'job-edit-0' }),
      proposal({ id: 'out-pending', in_scope: false }),
      proposal({ id: 'out-stale', in_scope: false, status: 'stale' }),
      proposal({ id: 'out-accepted', in_scope: false, status: 'accepted' }),
    ],
    { last: lastRun() },
  );

  it('to review are the pending ones within the selections', () => {
    expect(proposalsToReview(list).map(({ id }) => id)).toEqual(['in-pending']);
  });

  it('outside the selections are the pending and stale suggestions', () => {
    expect(outsideSuggestions(list).map(({ id }) => id)).toEqual(['out-pending', 'out-stale']);
  });

  it('to undo as a batch are the accepted ones of the latest run whose comment is still marked', () => {
    expect(appliedInLastRun(list, ['m-1']).map(({ id }) => id)).toEqual(['in-accepted']);
    expect(appliedInLastRun(list, [])).toEqual([]);
  });
});
