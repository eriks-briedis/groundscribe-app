/** Test support: generated documents and the comparison the round-trip tests use. */
import fc from 'fast-check';
import type { Node as ProseMirrorNode } from '@tiptap/pm/model';

import { documentFromJSON, documentToJSON, marks, nodes, schema } from '../schema/schema';
import type { DocumentJSON } from '../types';

const ANNOTATIONS = new Set(['claim', 'comment']);

function comparableNode(node: ProseMirrorNode): ProseMirrorNode {
  if (node.isText) return node.mark(node.marks.filter((mark) => !ANNOTATIONS.has(mark.type.name)));
  const attrs = 'id' in node.attrs ? { ...node.attrs, id: null } : node.attrs;
  // Creating from an array joins text nodes that became equal once annotations were removed.
  return node.type.create(attrs, node.children.map(comparableNode));
}

/** A document without block ids and annotation marks: what Markdown is able to carry. */
export function comparable(doc: DocumentJSON): DocumentJSON {
  return documentToJSON(comparableNode(documentFromJSON(doc)));
}

const WORD_CHARS = ['a', 'b', 'Z', 'é', '1', '0', '9', '😀'];
const SYNTAX_CHARS = ['*', '_', '#', '>', '-', '+', '=', '~', '`', '[', ']', '(', ')', '!', '<', '&', ';', '.', ':', '\\', '|', '"', '^', '/', 'x'];
const SPACE_CHARS = [' ', ' ', ' ', '\t', ' '];

const proseText = fc
  .array(fc.oneof(fc.constantFrom(...WORD_CHARS), fc.constantFrom(...SYNTAX_CHARS), fc.constantFrom(...SPACE_CHARS)), {
    minLength: 1,
    maxLength: 8,
  })
  .map((chars) => chars.join(''));

const HREFS = [
  'https://example.com',
  'https://example.com/a_(b)?q=1&r=<2>&amp;',
  'mailto:writer@example.com',
  'http://example.com/\\path*[x]',
];

const formatting = fc
  .record({
    bold: fc.boolean(),
    italic: fc.boolean(),
    code: fc.boolean(),
    href: fc.option(fc.constantFrom(...HREFS), { nil: null, freq: 4 }),
    claimId: fc.option(fc.constantFrom('c1', 'c2'), { nil: null, freq: 4 }),
    commentId: fc.option(fc.constantFrom('m1', 'm2'), { nil: null, freq: 4 }),
  })
  .map(({ bold, italic, code, href, claimId, commentId }) => [
    ...(bold ? [marks.bold.create()] : []),
    ...(italic ? [marks.italic.create()] : []),
    ...(code ? [marks.code.create()] : []),
    ...(href ? [marks.link.create({ href })] : []),
    ...(claimId ? [marks.claim.create({ claimId })] : []),
    ...(commentId ? [marks.comment.create({ commentId })] : []),
  ]);

const textNode = fc.tuple(proseText, formatting).map(([text, textMarks]) => schema.text(text, textMarks));

/** Inline content that is never empty and never ends in a hard break (Markdown cannot say either). */
const paragraphContent = fc
  .tuple(fc.array(fc.oneof({ weight: 5, arbitrary: textNode }, { weight: 1, arbitrary: fc.constant(nodes.hardBreak.create()) }), { maxLength: 5 }), textNode)
  .map(([before, last]) => [...before, last]);

const paragraph = paragraphContent.map((content) => nodes.paragraph.create(null, content));
const emptyParagraph = fc.constant(nodes.paragraph.create());

const heading = fc
  .tuple(fc.constantFrom(1, 2, 3), fc.array(textNode, { maxLength: 3 }))
  .map(([level, content]) => nodes.heading.create({ level }, content));

const codeText = fc
  .array(fc.constantFrom('a', 'b', ' ', ' ', '\n', '\n', '`', '~', '#', '-', '>', '*', '\t'), { maxLength: 12 })
  .map((chars) => chars.join(''));

const codeBlock = fc
  .tuple(fc.constantFrom(null, 'ts', 'c++', 'python'), codeText)
  .map(([language, text]) => nodes.codeBlock.create({ language }, text === '' ? [] : [schema.text(text)]));

const horizontalRule = fc.constant(nodes.horizontalRule.create());

/** A cell holds text with any mark but a claim. */
const cellContent = fc
  .array(
    fc.tuple(proseText, formatting).map(([value, textMarks]) => schema.text(value, textMarks.filter((mark) => mark.type !== marks.claim))),
    { maxLength: 3 },
  );

/** A table of one to four columns and up to three rows below its header, as Markdown can write one. */
const table = fc.integer({ min: 1, max: 4 }).chain((width) => {
  const row = fc.array(cellContent, { minLength: width, maxLength: width });
  const alignments = fc.array(fc.constantFrom('left', 'center', 'right', null), { minLength: width, maxLength: width });
  return fc.tuple(row, fc.array(row, { maxLength: 3 }), alignments).map(([header, rows, align]) =>
    nodes.table.create({ align, origin: null }, [
      nodes.tableRow.create(null, header.map((content) => nodes.tableHeader.create(null, content))),
      ...rows.map((cells) => nodes.tableRow.create(null, cells.map((content) => nodes.tableCell.create(null, content)))),
    ]),
  );
});

function containers(depth: number): fc.Arbitrary<ProseMirrorNode> {
  const inner = fc.array(block(depth - 1), { minLength: 1, maxLength: 3 });
  const notParagraph = block(depth - 1).filter((node) => node.type !== nodes.paragraph);
  const listItem = fc
    .oneof(
      fc.tuple(paragraph, fc.array(block(depth - 1), { maxLength: 2 })).map(([first, rest]) => [first, ...rest]),
      emptyParagraph.map((only) => [only]),
      // An empty first paragraph survives only when the next block is not a paragraph.
      fc.tuple(emptyParagraph, notParagraph, fc.array(block(depth - 1), { maxLength: 1 })).map(([first, second, rest]) => [first, second, ...rest]),
    )
    .map((children) => nodes.listItem.create(null, children));
  const items = fc.array(listItem, { minLength: 1, maxLength: 3 });

  return fc.oneof(
    fc.oneof(inner, emptyParagraph.map((only) => [only])).map((children) => nodes.blockquote.create(null, children)),
    items.map((children) => nodes.bulletList.create(null, children)),
    fc.tuple(fc.constantFrom(1, 1, 2, 7, 42), items).map(([start, children]) => nodes.orderedList.create({ start }, children)),
  );
}

function block(depth: number): fc.Arbitrary<ProseMirrorNode> {
  const leaves = [paragraph, paragraph, heading, codeBlock, horizontalRule];
  return depth <= 0 ? fc.oneof(...leaves) : fc.oneof(...leaves, containers(depth), containers(depth));
}

/**
 * Documents over the whole schema, in the form Markdown can carry: no empty
 * paragraph except alone in a list item, quotation or document (or opening a
 * list item before a non-paragraph), and no hard break ending a paragraph.
 */
export const documentArbitrary: fc.Arbitrary<DocumentJSON> = fc
  .oneof(
    // A table stands at the top level only.
    { weight: 9, arbitrary: fc.array(fc.oneof({ weight: 8, arbitrary: block(3) }, { weight: 1, arbitrary: table }), { minLength: 1, maxLength: 5 }) },
    { weight: 1, arbitrary: emptyParagraph.map((only) => [only]) },
  )
  .map((children) => documentToJSON(nodes.doc.create(null, children)));

const MARKDOWN_FRAGMENTS = [
  '# ', '## ', '#### ', '- ', '* ', '+ ', '1. ', '2) ', '> ', '```', '~~~', '---', '***', '===', '    ', '  ', '\n', '\n', '\n\n',
  '**', '*', '_', '__', '`', '``', '[', '](https://example.com)', '](/relative)', '![', '<', '>', '<b>', '</b>', '<!-- x -->',
  '&amp;', '&#', '\\', '\\\n', '  \n', '|', '| a | b |\n|---|---|\n', 'a', 'b c', 'word', ' ', '1', '.', ')', '(', '!', ':', '[^1]', 'TODO: ', '\t', 'é', ' ',
];

/** Arbitrary Markdown-flavoured text, valid or not. */
export const markdownArbitrary: fc.Arbitrary<string> = fc
  .array(fc.constantFrom(...MARKDOWN_FRAGMENTS), { maxLength: 30 })
  .map((fragments) => fragments.join(''));
