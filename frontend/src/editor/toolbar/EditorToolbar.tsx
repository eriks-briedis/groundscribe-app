/**
 * The formatting toolbar.
 *
 * One tab stop: Tab enters and leaves the toolbar, the arrow keys (and Home
 * and End) move between its controls. Toggle buttons say whether they are on
 * with `aria-pressed`. Using a control with the pointer does not take the
 * selection away from the article.
 *
 * On a phone it is one row that scrolls sideways, with controls the size of a
 * fingertip. Its pop-ups hang from the toolbar itself and not from the control
 * that opened them, because a row that scrolls would cut them off.
 */
import type { Editor } from '@tiptap/core';
import { useEditorState } from '@tiptap/react';
import { useCallback, useRef, useState, type ButtonHTMLAttributes, type KeyboardEvent, type ReactNode } from 'react';

import { buttonClassName } from '@/ui/Button';
import { Icon } from '@/ui/Icon';
import { IconButton } from '@/ui/IconButton';
import { useDismiss } from '@/ui/useDismiss';

import { BlockTypeMenu } from './BlockTypeMenu';
import { applyLink, readToolbarState, removeLink, setBlockType, toggleCode } from './formatting';
import { LinkPopover } from './LinkPopover';
import { TableMenu } from './TableMenu';

export interface EditorToolbarProps {
  editor: Editor;
  linkOpen: boolean;
  onLinkOpenChange: (open: boolean) => void;
  /** Without it the toolbar has no comment button. */
  onRequestComment?: () => void;
  /** Without it the Table menu has no way to choose a table from a source. */
  onRequestSourceTable?: () => void;
  /** Undo and redo lead the toolbar, where the page has no room for them in its header. */
  withHistory?: boolean;
}

type ItemName = 'undo' | 'redo' | 'block' | 'bold' | 'italic' | 'link' | 'bulletList' | 'orderedList' | 'blockquote' | 'code' | 'table' | 'comment';

/** The controls in the order they stand, which is where the toolbar's one tab stop goes when its own control is not available. */
const ITEM_ORDER: readonly ItemName[] = ['undo', 'redo', 'block', 'bold', 'italic', 'link', 'bulletList', 'orderedList', 'blockquote', 'code', 'table', 'comment'];

const ITEM_SELECTOR = '[data-toolbar-item]:not(:disabled)';

interface ToggleProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  pressed: boolean;
  modifier?: string;
  children: ReactNode;
}

function Toggle({ pressed, modifier, children, ...button }: ToggleProps) {
  const extra = ['editor-toolbar__button', modifier ? `editor-toolbar__button--${modifier}` : ''].join(' ').trim();
  return (
    <button {...button} type="button" className={buttonClassName('quiet', 'sm', false, extra)} aria-pressed={pressed}>
      {children}
    </button>
  );
}

export function EditorToolbar({ editor, linkOpen, onLinkOpenChange, onRequestComment, onRequestSourceTable, withHistory = false }: EditorToolbarProps) {
  const state = useEditorState({ editor, selector: ({ editor: current }) => readToolbarState(current) });
  const [tabStop, setTabStop] = useState<ItemName>('block');
  const linkAnchor = useRef<HTMLSpanElement>(null);
  const closeLink = useCallback(() => onLinkOpenChange(false), [onLinkOpenChange]);
  useDismiss(linkAnchor, linkOpen, closeLink);

  // A cell holds text and nothing else: no block type, list or quotation can be made in one.
  const inTable = state.table !== null;
  const unavailable: Partial<Record<ItemName, boolean>> = {
    comment: !state.hasSelection,
    undo: !state.canUndo,
    redo: !state.canRedo,
    block: inTable,
    bulletList: inTable,
    orderedList: inTable,
    blockquote: inTable,
  };
  // A disabled button cannot hold the toolbar's one tab stop.
  const stop = unavailable[tabStop] ? (ITEM_ORDER.find((name) => !unavailable[name]) ?? 'bold') : tabStop;
  const item = (name: ItemName): ButtonHTMLAttributes<HTMLButtonElement> & { 'data-toolbar-item': '' } => ({
    'data-toolbar-item': '',
    tabIndex: name === stop ? 0 : -1,
    onFocus: () => setTabStop(name),
    onMouseDown: (event) => event.preventDefault(),
  });

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!(event.target instanceof HTMLElement) || !event.target.matches(ITEM_SELECTOR)) return;
    const items = [...event.currentTarget.querySelectorAll<HTMLElement>(ITEM_SELECTOR)];
    const at = items.indexOf(event.target);
    const targets: Record<string, number> = {
      ArrowRight: (at + 1) % items.length,
      ArrowLeft: (at - 1 + items.length) % items.length,
      Home: 0,
      End: items.length - 1,
    };
    const target = targets[event.key];
    if (target === undefined) return;
    event.preventDefault();
    items[target]?.focus();
  };

  return (
    <div className="editor-toolbar" role="toolbar" aria-label="Formatting" onKeyDown={onKeyDown}>
      <div className="editor-toolbar__items">
        {withHistory ? (
          <>
            <IconButton {...item('undo')} icon="undo" label="Undo" size="sm" className="editor-toolbar__button" disabled={!state.canUndo} onClick={() => editor.chain().focus().undo().run()} />
            <IconButton {...item('redo')} icon="redo" label="Redo" size="sm" className="editor-toolbar__button" disabled={!state.canRedo} onClick={() => editor.chain().focus().redo().run()} />
          </>
        ) : null}
        <BlockTypeMenu value={state.blockType} onSelect={(type) => setBlockType(editor, type)} itemProps={item('block')} disabled={inTable} />
        <Toggle {...item('bold')} pressed={state.bold} modifier="bold" aria-label="Bold" aria-keyshortcuts="Control+B Meta+B" onClick={() => editor.chain().focus().toggleBold().run()}>
          B
        </Toggle>
        <Toggle {...item('italic')} pressed={state.italic} modifier="italic" aria-label="Italic" aria-keyshortcuts="Control+I Meta+I" onClick={() => editor.chain().focus().toggleItalic().run()}>
          I
        </Toggle>
        <span className="editor-toolbar__anchor" ref={linkAnchor}>
          <Toggle
            {...item('link')}
            pressed={state.link !== null}
            aria-haspopup="dialog"
            aria-expanded={linkOpen}
            aria-keyshortcuts="Control+K Meta+K"
            onClick={() => onLinkOpenChange(!linkOpen)}
          >
            Link
          </Toggle>
          {linkOpen ? (
            <LinkPopover
              current={state.link}
              onApply={(address) => {
                const applied = applyLink(editor, address);
                if (applied) closeLink();
                return applied;
              }}
              onRemove={() => {
                removeLink(editor);
                closeLink();
              }}
              onCancel={() => {
                closeLink();
                editor.commands.focus();
              }}
            />
          ) : null}
        </span>
        <Toggle {...item('bulletList')} pressed={state.bulletList} disabled={inTable} onClick={() => editor.chain().focus().toggleBulletList().run()}>
          List
        </Toggle>
        <Toggle {...item('orderedList')} pressed={state.orderedList} disabled={inTable} aria-label="1. List (numbered)" onClick={() => editor.chain().focus().toggleOrderedList().run()}>
          1. List
        </Toggle>
        <Toggle {...item('blockquote')} pressed={state.blockquote} disabled={inTable} onClick={() => editor.chain().focus().toggleBlockquote().run()}>
          Quote
        </Toggle>
        <Toggle {...item('code')} pressed={state.code} onClick={() => toggleCode(editor)}>
          Code
        </Toggle>
        <TableMenu editor={editor} controls={state.table} onRequestSourceTable={onRequestSourceTable} itemProps={item('table')} />
        {onRequestComment ? (
          <button
            {...item('comment')}
            type="button"
            className={buttonClassName('primary', 'sm', false, 'editor-toolbar__comment')}
            aria-keyshortcuts="Control+Alt+M Meta+Alt+M"
            title="Comment on selection"
            disabled={!state.hasSelection}
            onClick={onRequestComment}
          >
            <Icon name="comment" size={18} className="editor-toolbar__comment-icon" />
            <span className="editor-toolbar__comment-label">Comment on selection</span>
          </button>
        ) : null}
      </div>
    </div>
  );
}
