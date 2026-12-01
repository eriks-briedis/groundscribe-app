/**
 * The fixtures the server's tests use, read by the editor as well: where the
 * two disagree about a document's text or its annotations, one of
 * them is wrong, and this is where it shows.
 */
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { blockText, extractAnnotations, type ExtractedAnnotation } from './anchors';
import { documentToMarkdown } from './markdown';
import { documentFromJSON } from './schema/schema';
import type { DocumentJSON } from './types';

interface ExpectedBlock {
  id: string;
  type: string;
  depth: number;
  text: string;
}

interface Fixture {
  description: string;
  document: DocumentJSON;
  expected: {
    title: string;
    markdown: string;
    wordCount: number;
    blocks: ExpectedBlock[];
    annotations: ExtractedAnnotation[];
  };
}

const DIRECTORY = join(import.meta.dirname, '../../../backend/tests/fixtures/documents');

const fixtures: [string, Fixture][] = readdirSync(DIRECTORY)
  .filter((name) => name.endsWith('.json'))
  .sort()
  .map((name) => [name, JSON.parse(readFileSync(join(DIRECTORY, name), 'utf-8')) as Fixture]);

describe('the shared document fixtures', () => {
  it('are there', () => {
    expect(fixtures.length).toBeGreaterThan(0);
  });

  describe.each(fixtures)('%s', (_name, fixture) => {
    const parsed = documentFromJSON(fixture.document);
    const blocks: { id: string; type: string; text: string }[] = [];
    parsed.descendants((node) => {
      if (!node.isTextblock) return true;
      blocks.push({ id: node.attrs.id as string, type: node.type.name, text: blockText(node) });
      return false;
    });

    it('is accepted by the editor', () => {
      expect(() => documentFromJSON(fixture.document)).not.toThrow();
    });

    it('has the text blocks, in order, that the server found', () => {
      expect(blocks.map(({ text }) => text)).toEqual(fixture.expected.blocks.map(({ text }) => text));
      expect(blocks.map(({ id, type }) => ({ id, type }))).toEqual(
        fixture.expected.blocks.map(({ id, type }) => ({ id, type })),
      );
    });

    it('has the annotations the server found', () => {
      expect(extractAnnotations(parsed)).toEqual(fixture.expected.annotations);
    });

    it('is exported as the Markdown the server writes', () => {
      expect(documentToMarkdown(fixture.document)).toBe(fixture.expected.markdown);
    });
  });
});
