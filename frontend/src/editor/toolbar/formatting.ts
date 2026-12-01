/** What the toolbar shows about the selection, and what its buttons do. */
import type { Editor } from '@tiptap/core';

import { normaliseHref } from '../schema/link';
import { selectedCell, tableControls, type TableControls } from '../tableCommands';

export type BlockType = 'paragraph' | 'heading1' | 'heading2' | 'heading3';

export const BLOCK_TYPES: readonly { type: BlockType; label: string; level: 1 | 2 | 3 | null }[] = [
  { type: 'paragraph', label: 'Paragraph', level: null },
  { type: 'heading1', label: 'Heading 1', level: 1 },
  { type: 'heading2', label: 'Heading 2', level: 2 },
  { type: 'heading3', label: 'Heading 3', level: 3 },
];

export interface ToolbarState {
  blockType: BlockType;
  bold: boolean;
  italic: boolean;
  /** The address of the link at the selection, or `null`. */
  link: string | null;
  bulletList: boolean;
  orderedList: boolean;
  blockquote: boolean;
  code: boolean;
  /** What can be done to the table the caret is in; `null` when it is not in one. */
  table: TableControls | null;
  hasSelection: boolean;
  canUndo: boolean;
  canRedo: boolean;
}

export function readToolbarState(editor: Editor): ToolbarState {
  const heading = BLOCK_TYPES.find(({ level }) => level !== null && editor.isActive('heading', { level }));
  return {
    blockType: heading?.type ?? 'paragraph',
    bold: editor.isActive('bold'),
    italic: editor.isActive('italic'),
    link: editor.isActive('link') ? ((editor.getAttributes('link').href as string | undefined) ?? null) : null,
    bulletList: editor.isActive('bulletList'),
    orderedList: editor.isActive('orderedList'),
    blockquote: editor.isActive('blockquote'),
    code: editor.isActive('code') || editor.isActive('codeBlock'),
    table: tableControls(editor),
    hasSelection: !editor.state.selection.empty,
    canUndo: editor.can().undo(),
    canRedo: editor.can().redo(),
  };
}

export function setBlockType(editor: Editor, type: BlockType): void {
  const level = BLOCK_TYPES.find((candidate) => candidate.type === type)?.level ?? null;
  if (level === null) editor.chain().focus().setParagraph().run();
  else editor.chain().focus().setHeading({ level }).run();
}

/**
 * One Code button for both kinds of code: inline for a range inside one text
 * block (or a caret already in inline code), a code block otherwise. A cell
 * holds no block, so there it is always inline.
 */
export function toggleCode(editor: Editor): void {
  const { $from, $to, empty } = editor.state.selection;
  const rangeInOneBlock = !empty && $from.sameParent($to) && !$from.parent.type.spec.code;
  if (rangeInOneBlock || (empty && editor.isActive('code')) || selectedCell(editor)) editor.chain().focus().toggleCode().run();
  else editor.chain().focus().toggleCodeBlock().run();
}

/**
 * Links the selection, updates the link the selection is in, or, with nothing
 * selected, inserts the address as linked text. False when the address is not
 * one a link may have.
 */
export function applyLink(editor: Editor, address: string): boolean {
  const href = normaliseHref(address);
  if (href === null) return false;
  const chain = editor.chain().focus();
  if (editor.isActive('link')) chain.extendMarkRange('link').setMark('link', { href }).run();
  else if (!editor.state.selection.empty) chain.setMark('link', { href }).run();
  else chain.insertContent({ type: 'text', text: href, marks: [{ type: 'link', attrs: { href } }] }).run();
  return true;
}

export function removeLink(editor: Editor): void {
  editor.chain().focus().extendMarkRange('link').unsetMark('link').run();
}
