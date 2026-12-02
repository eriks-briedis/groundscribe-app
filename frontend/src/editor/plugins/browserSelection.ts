/**
 * Keeps the editor's selection in step with the one the browser holds.
 *
 * The browser moves the selection first (a double-click selects a word, a drag extends it) and tells the page in a
 * later task, so for a moment the editor's state still holds the old one. ProseMirror writes its state's selection
 * back to the page whenever it redraws and a moment after the editor gains focus: anything that lands in that gap,
 * such as a claim whose state was just read or a sheet that closes and hands the focus back, would put the old
 * selection in place of the writer's, and the next keystroke would go there.
 *
 * `adoptBrowserSelection` closes the gap. It runs when the editor gains focus, and before anything that comes from
 * outside the writer's hands changes the editor.
 */
import { Extension } from '@tiptap/core';
import { Plugin, PluginKey, Selection, TextSelection } from '@tiptap/pm/state';
import type { EditorView } from '@tiptap/pm/view';

/** The selection the editor held when it lost the focus, followed through changes to the text; `null` before that. */
const leftWith = new PluginKey<Selection | null>('browserSelection');

/** Takes the selection the browser holds in the editor as the editor's own, if the editor has not heard of it yet. */
export function adoptBrowserSelection(view: EditorView): void {
  const { state } = view;
  // Without the focus the editor does not write its selection to the page, so there is nothing to lose. A node or a
  // cell selection is not drawn as a range in the page and is left as it is.
  if (view.composing || !view.hasFocus() || !(state.selection instanceof TextSelection)) return;
  const held = (view.root as Document).getSelection();
  if (!held?.anchorNode || !held.focusNode || !view.dom.contains(held.anchorNode) || !view.dom.contains(held.focusNode)) return;

  const anchor = view.posAtDOM(held.anchorNode, held.anchorOffset);
  const head = view.posAtDOM(held.focusNode, held.focusOffset);
  if (anchor === state.selection.anchor && head === state.selection.head) return;
  // Focusing the article from somewhere else leaves the browser's caret at the start of the text, which is nobody's
  // choice; the view puts its own selection back.
  if (anchor === head && anchor === Selection.atStart(state.doc).from) return;
  view.dispatch(state.tr.setSelection(TextSelection.between(state.doc.resolve(anchor), state.doc.resolve(head))));
}

export const BrowserSelection = Extension.create({
  name: 'browserSelection',

  addProseMirrorPlugins() {
    return [
      new Plugin<Selection | null>({
        key: leftWith,
        state: {
          init: () => null,
          apply(transaction, kept) {
            const left = transaction.getMeta(leftWith) as { selection: Selection } | undefined;
            if (left) return left.selection;
            return kept && transaction.docChanged ? kept.map(transaction.doc, transaction.mapping) : kept;
          },
        },
        props: {
          handleDOMEvents: {
            blur(view) {
              view.dispatch(view.state.tr.setMeta(leftWith, { selection: view.state.selection }).setMeta('addToHistory', false));
              return false;
            },
            // Before the view's own handler for the same event, which writes its selection to the page a moment later.
            focus(view) {
              // If the selection was set from outside while the editor was out of focus, the page still holds the
              // old one, and it is the new one that counts.
              const kept = leftWith.getState(view.state);
              if (kept?.eq(view.state.selection)) adoptBrowserSelection(view);
              return false;
            },
          },
        },
      }),
    ];
  },
});
