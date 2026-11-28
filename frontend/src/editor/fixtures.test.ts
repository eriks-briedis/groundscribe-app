/**
 * The fixtures the server's tests use, read by the editor as well: where the
 * two disagree about a document's text, its annotations or its title, one of
 * them is wrong, and this is where it shows.
 */
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import type { StoredDocument } from '@/api/projects';
import { titleFromDocument } from '@/screens/editor/documentTitle';

import { blockText, extractAnnotations, type ExtractedAnnotation } from './anchors';
import { documentFromJSON } from './schema/schema';
import type { DocumentJSON, NodeJSON } from './types';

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

/** Whether the document has a level-1 heading, which is where the web app takes a title from. */
const hasTitleHeading = (node: NodeJSON): boolean =>
  (node.type === 'heading' && node.attrs?.level === 1) || (node.content ?? []).some(hasTitleHeading);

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

    const stored = fixture.document as unknown as StoredDocument;
    if (hasTitleHeading(fixture.document)) {
      it('has the title the server derived from its first level-1 heading', () => {
        expect(titleFromDocument(stored, 'Untitled')).toBe(fixture.expected.title);
      });
    } else {
      // The server falls back to how the text begins; the web app has no such rule and keeps the title it has.
      it('has no level-1 heading, so the web app keeps the title it has', () => {
        expect(titleFromDocument(stored, 'kept')).toBe('kept');
      });
    }
  });
});
