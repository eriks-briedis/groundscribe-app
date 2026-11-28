/**
 * Markdown to document.
 *
 * Walks the token stream of the CommonMark parser and builds schema nodes, so
 * anything the schema cannot hold is decided here, visibly:
 * - heading levels 4 to 6 become level 3;
 * - an image becomes its Markdown source as text;
 * - a line break inside a heading becomes a space;
 * - link titles are not kept.
 */
import type { Token } from 'markdown-it';
import type { Mark, Node as ProseMirrorNode } from '@tiptap/pm/model';

import { ensureBlockIds } from '../blockIds';
import { documentToJSON, marks, nodes, schema } from '../schema/schema';
import type { DocumentJSON } from '../types';
import { commonmark } from './commonmark';

const MAX_HEADING_LEVEL = 3;

class TokenCursor {
  private index = 0;

  constructor(private readonly tokens: readonly Token[]) {}

  peek(): Token | undefined {
    return this.tokens[this.index];
  }

  next(): Token {
    const token = this.tokens[this.index];
    if (!token) throw new Error('Markdown token stream ended inside a block');
    this.index += 1;
    return token;
  }
}

function imageSource(token: Token): string {
  return `![${token.content}](${token.attrGet('src') ?? ''})`;
}

function inlineNodes(tokens: readonly Token[], allowBreaks: boolean): ProseMirrorNode[] {
  const result: ProseMirrorNode[] = [];
  let active: readonly Mark[] = [];
  const text = (content: string, extra: readonly Mark[] = []) => {
    if (content === '') return;
    result.push(schema.text(content, extra.reduce((set, mark) => mark.addToSet(set), active)));
  };
  const open = (mark: Mark) => {
    active = mark.addToSet(active);
  };
  const close = (name: 'bold' | 'italic' | 'link') => {
    active = marks[name].removeFromSet(active);
  };

  for (const token of tokens) {
    switch (token.type) {
      case 'text':
        text(token.content);
        break;
      case 'code_inline':
        text(token.content, [marks.code.create()]);
        break;
      case 'softbreak':
        text(' ');
        break;
      case 'hardbreak':
        if (allowBreaks) result.push(nodes.hardBreak.create());
        else text(' ');
        break;
      case 'strong_open':
        open(marks.bold.create());
        break;
      case 'strong_close':
        close('bold');
        break;
      case 'em_open':
        open(marks.italic.create());
        break;
      case 'em_close':
        close('italic');
        break;
      case 'link_open':
        open(marks.link.create({ href: token.attrGet('href') }));
        break;
      case 'link_close':
        close('link');
        break;
      case 'image':
        text(imageSource(token));
        break;
      default:
        // Nothing the parser emits may vanish: an unknown token keeps its text.
        text(token.content);
    }
  }
  return result;
}

function inlineContent(cursor: TokenCursor, allowBreaks: boolean): ProseMirrorNode[] {
  return inlineNodes(cursor.next().children ?? [], allowBreaks);
}

/** The text of a code token without the line end the parser adds after the last line. */
function codeText(token: Token): ProseMirrorNode[] {
  const content = token.content.replace(/\n$/, '');
  return content === '' ? [] : [schema.text(content)];
}

function language(token: Token): string | null {
  return token.info.trim().split(/\s+/)[0] || null;
}

function listItem(cursor: TokenCursor): ProseMirrorNode {
  const children = blocksUntil(cursor, 'list_item_close');
  // An item must open with a paragraph; `- # Heading` gets an empty one.
  if (children[0]?.type !== nodes.paragraph) children.unshift(nodes.paragraph.create());
  return nodes.listItem.create(null, children);
}

function listItems(cursor: TokenCursor, closing: string): ProseMirrorNode[] {
  const items: ProseMirrorNode[] = [];
  while (cursor.peek()?.type !== closing) {
    cursor.next();
    items.push(listItem(cursor));
  }
  cursor.next();
  return items;
}

function block(cursor: TokenCursor): ProseMirrorNode {
  const token = cursor.next();
  switch (token.type) {
    case 'paragraph_open': {
      const content = inlineContent(cursor, true);
      cursor.next();
      return nodes.paragraph.create(null, content);
    }
    case 'heading_open': {
      const content = inlineContent(cursor, false);
      cursor.next();
      const level = Math.min(Number(token.tag.slice(1)), MAX_HEADING_LEVEL);
      return nodes.heading.create({ level }, content);
    }
    case 'fence':
      return nodes.codeBlock.create({ language: language(token) }, codeText(token));
    case 'code_block':
      return nodes.codeBlock.create(null, codeText(token));
    case 'hr':
      return nodes.horizontalRule.create();
    case 'blockquote_open': {
      const children = blocksUntil(cursor, 'blockquote_close');
      return nodes.blockquote.create(null, children.length > 0 ? children : [nodes.paragraph.create()]);
    }
    case 'bullet_list_open':
      return nodes.bulletList.create(null, listItems(cursor, 'bullet_list_close'));
    case 'ordered_list_open':
      return nodes.orderedList.create(
        { start: Number(token.attrGet('start') ?? 1) },
        listItems(cursor, 'ordered_list_close'),
      );
    default:
      return nodes.paragraph.create(null, token.content === '' ? [] : [schema.text(token.content)]);
  }
}

function blocksUntil(cursor: TokenCursor, closing: string | null): ProseMirrorNode[] {
  const blocks: ProseMirrorNode[] = [];
  for (let token = cursor.peek(); token && token.type !== closing; token = cursor.peek()) {
    blocks.push(block(cursor));
  }
  if (closing) cursor.next();
  return blocks;
}

export function markdownToDocument(markdown: string): DocumentJSON {
  const blocks = blocksUntil(new TokenCursor(commonmark.parse(markdown, {})), null);
  const doc = nodes.doc.create(null, blocks.length > 0 ? blocks : [nodes.paragraph.create()]);
  doc.check();
  return documentToJSON(ensureBlockIds(doc));
}
