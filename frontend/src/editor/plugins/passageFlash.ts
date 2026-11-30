/**
 * Shows a stretch of the article for a moment, without selecting it or changing the document.
 *
 * A note of a review points at a passage that has no mark yet; choosing the note draws the passage so that the writer
 * sees where it is. The stretch follows the text through edits, and goes by itself.
 */
import { Extension } from '@tiptap/core';
import { Plugin, PluginKey } from '@tiptap/pm/state';
import { Decoration, DecorationSet, type EditorView } from '@tiptap/pm/view';

import type { TextSpan } from '../anchors';

const passageFlashKey = new PluginKey<TextSpan | null>('passageFlash');

/** How long the passage stays drawn. */
export const PASSAGE_FLASH_MS = 2500;

export const PassageFlash = Extension.create({
  name: 'passageFlash',

  addProseMirrorPlugins() {
    return [
      new Plugin<TextSpan | null>({
        key: passageFlashKey,
        state: {
          init: () => null,
          apply: (transaction, span) => {
            const set = transaction.getMeta(passageFlashKey) as { span: TextSpan | null } | undefined;
            if (set) return set.span;
            if (span === null || !transaction.docChanged) return span;
            const from = transaction.mapping.map(span.from);
            const to = transaction.mapping.map(span.to, -1);
            return from < to ? { from, to } : null;
          },
        },
        props: {
          decorations: (state) => {
            const span = passageFlashKey.getState(state);
            return span ? DecorationSet.create(state.doc, [Decoration.inline(span.from, span.to, { class: 'passage-flash' })]) : null;
          },
        },
      }),
    ];
  },
});

const timers = new WeakMap<EditorView, ReturnType<typeof setTimeout>>();

function setPassage(view: EditorView, span: TextSpan | null): void {
  view.dispatch(view.state.tr.setMeta(passageFlashKey, { span }).setMeta('addToHistory', false));
}

/** Draws the stretch, and scrolls it into view. A second call moves the drawing; it never piles up. */
export function flashPassage(view: EditorView, span: TextSpan): void {
  setPassage(view, span);
  const known = timers.get(view);
  if (known !== undefined) clearTimeout(known);
  timers.set(
    view,
    setTimeout(() => {
      timers.delete(view);
      if (!view.isDestroyed) setPassage(view, null);
    }, PASSAGE_FLASH_MS),
  );
  const { node } = view.domAtPos(span.from);
  const element = node instanceof Element ? node : node.parentElement;
  element?.scrollIntoView?.({ block: 'center' });
}
