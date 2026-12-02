import fc from 'fast-check';
import { describe, expect, it } from 'vitest';

import { documentToMarkdown, markdownToDocument } from './index';
import { comparable, documentArbitrary, markdownArbitrary } from './testing';

const RUNS = Number(process.env.FC_RUNS ?? 300);

describe('Markdown round trip', () => {
  it('reads an exported document back as the same document', () => {
    fc.assert(
      fc.property(documentArbitrary, (doc) => {
        expect(comparable(markdownToDocument(documentToMarkdown(doc)))).toEqual(comparable(doc));
      }),
      { numRuns: RUNS },
    );
  });

  it('is stable after one pass over arbitrary Markdown', () => {
    fc.assert(
      fc.property(markdownArbitrary, (markdown) => {
        const once = documentToMarkdown(markdownToDocument(markdown));
        expect(documentToMarkdown(markdownToDocument(once))).toBe(once);
      }),
      { numRuns: RUNS },
    );
  });

  it('is stable over a fence whose first line could be the header row of a table', () => {
    const once = documentToMarkdown(markdownToDocument('```|| a | b |\n|---|---|\n'));
    expect(once).toBe('```\n|---|---|\n```\n');
    expect(documentToMarkdown(markdownToDocument(once))).toBe(once);
  });

  it('never writes block ids or annotation ids', () => {
    fc.assert(
      fc.property(documentArbitrary, (doc) => {
        const ids = JSON.stringify(doc).match(/"(?:id|claimId|commentId)":"([^"]+)"/g) ?? [];
        const markdown = documentToMarkdown(doc);
        for (const id of ids) expect(markdown).not.toContain(id.split('"')[3]);
      }),
      { numRuns: 50 },
    );
  });
});
