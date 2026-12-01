import MarkdownIt, { type MarkdownIt as Parser } from 'markdown-it';

import { isAllowedHref } from '../schema/link';

function configured(parser: Parser): Parser {
  // A link the schema would refuse is left as the text the author wrote.
  parser.validateLink = isAllowedHref;
  // Destinations are stored as written, so an exported link reads back unchanged.
  parser.normalizeLink = (url) => url;
  return parser;
}

/**
 * The CommonMark parser, used by the serializer through its character classes, and by the import for what a
 * table that the document cannot hold is read as.
 *
 * HTML is off: raw HTML in the input stays visible text and can never become
 * markup. Tables and other extensions are not enabled, so they stay text too.
 */
export const commonmark = configured(new MarkdownIt('commonmark', { html: false }));

/** The same with GFM pipe tables, which is how an import reads a document. The other extensions stay text. */
export const commonmarkWithTables = configured(new MarkdownIt('commonmark', { html: false }).enable('table'));
