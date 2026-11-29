import { describe, expect, it } from 'vitest';

import { claim, evidence } from '@/test/claims';

import { footnotesFor } from './footnotes';

const linked = (id: string, ...links: Parameters<typeof evidence>[0][]) =>
  claim({ id, state: 'evidence_linked', evidence: links.map((link, index) => evidence({ id: `e-${index}`, ...link })) });

describe('the footnotes for the claims of an article', () => {
  it('names the source, its revision and the place in words', () => {
    const notes = footnotesFor([linked('c-1', { source_revision_ordinal: 3, locator: { line_start: 14, line_end: 14 } })]);

    expect(notes).toEqual({ 'c-1': 'eval-run-notes.md, revision 3, line 14' });
  });

  it('names a whole file as such', () => {
    const notes = footnotesFor([linked('c-1', { locator: null, segment_ordinal: null, stance: 'cited' })]);

    expect(notes['c-1']).toBe('eval-run-notes.md, revision 1, whole file');
  });

  it('uses the first link that supports the claim or was cited, and is not out of date', () => {
    const notes = footnotesFor([
      linked(
        'c-1',
        { stale: true, source: { id: 's-1', name: 'old.md' } },
        { stance: 'contradicts', source: { id: 's-2', name: 'against.md' } },
        { stance: 'cited', source: { id: 's-3', name: 'cited.md' } },
        { stance: 'supports', source: { id: 's-4', name: 'supports.md' } },
      ),
    ]);

    expect(notes['c-1']).toMatch(/^cited\.md/);
  });

  it.each(['unchecked', 'needs_rechecking', 'unsupported', 'contradicted', 'resolved'] as const)(
    'leaves out a %s claim, whatever it is linked to',
    (state) => {
      expect(footnotesFor([claim({ id: 'c-1', state, evidence: [evidence()] })])).toEqual({});
    },
  );

  it('leaves out a claim with no link that can be followed', () => {
    expect(footnotesFor([linked('c-1'), linked('c-2', { stale: true }), linked('c-3', { stance: 'contradicts' })])).toEqual({});
  });

  it('leaves out a claim that is no longer marked in the article', () => {
    expect(footnotesFor([{ ...linked('c-1', {}), attached: false }])).toEqual({});
  });
});
