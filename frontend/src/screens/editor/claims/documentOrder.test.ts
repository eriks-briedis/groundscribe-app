import { describe, expect, it } from 'vitest';

import { claim as claimMark, doc, paragraph, text } from '@/editor/testing';
import { claim } from '@/test/claims';

import { claimsInDocumentOrder, nextClaimInStatus } from './documentOrder';

const ARTICLE = doc(
  paragraph('b1', text('First. '), text('a sentence', claimMark('c-late')), text(' then '), text('another', claimMark('c-early'))),
  paragraph('b2', text('and more', claimMark('c-last'))),
);

describe('the claims in reading order', () => {
  it('lists the claims as they appear in the document, not in any other order', () => {
    expect(claimsInDocumentOrder(ARTICLE)).toEqual(['c-late', 'c-early', 'c-last']);
  });
});

describe('the next claim in a state', () => {
  const order = ['c-1', 'c-2', 'c-3', 'c-4'];
  const claims = new Map(
    [claim({ id: 'c-1', state: 'contradicted' }), claim({ id: 'c-2', state: 'unchecked' }), claim({ id: 'c-3', state: 'contradicted' }), claim({ id: 'c-4', state: 'contradicted' })].map(
      (each) => [each.id, each],
    ),
  );

  it('starts with the first one when nothing is selected', () => {
    expect(nextClaimInStatus(order, claims, 'contradicted', null)).toBe('c-1');
  });

  it('goes to the next one after the selected claim', () => {
    expect(nextClaimInStatus(order, claims, 'contradicted', 'c-1')).toBe('c-3');
    expect(nextClaimInStatus(order, claims, 'contradicted', 'c-2')).toBe('c-3');
  });

  it('starts again from the top after the last one', () => {
    expect(nextClaimInStatus(order, claims, 'contradicted', 'c-4')).toBe('c-1');
  });

  it('stays on the only claim in the state', () => {
    expect(nextClaimInStatus(order, claims, 'unchecked', 'c-2')).toBe('c-2');
  });

  it('gives nothing when no marked claim is in the state', () => {
    expect(nextClaimInStatus(order, claims, 'resolved', null)).toBeNull();
  });

  it('leaves out a claim that is no longer marked in the document', () => {
    expect(nextClaimInStatus(['c-2', 'c-3'], claims, 'contradicted', null)).toBe('c-3');
  });
});
