import MarkdownIt from 'markdown-it';

import { isAllowedHref } from '../schema/link';

/**
 * The one CommonMark parser, used for import, for paste and (through its
 * character classes) by the serializer, so both directions agree.
 *
 * HTML is off: raw HTML in the input stays visible text and can never become
 * markup. Tables and other extensions are not enabled, so they stay text too.
 */
export const commonmark = new MarkdownIt('commonmark', { html: false });

// A link the schema would refuse is left as the text the author wrote.
commonmark.validateLink = isAllowedHref;
// Destinations are stored as written, so an exported link reads back unchanged.
commonmark.normalizeLink = (url) => url;
