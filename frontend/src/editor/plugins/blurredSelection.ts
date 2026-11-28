/**
 * Keeps the selection visible while focus is elsewhere.
 *
 * Commenting on a selection or entering a link address moves focus out of the
 * article; the text being acted on stays highlighted meanwhile.
 */
import { Extension } from '@tiptap/core';
import { Plugin, PluginKey } from '@tiptap/pm/state';
import { Decoration, DecorationSet } from '@tiptap/pm/view';

const blurredSelectionKey = new PluginKey<boolean>('blurredSelection');

export const BlurredSelection = Extension.create({
  name: 'blurredSelection',

  addProseMirrorPlugins() {
    return [
      new Plugin<boolean>({
        key: blurredSelectionKey,
        state: {
          init: () => false,
          apply: (transaction, blurred) => (transaction.getMeta(blurredSelectionKey) as boolean | undefined) ?? blurred,
        },
        props: {
          decorations(state) {
            const { from, to, empty } = state.selection;
            if (empty || !blurredSelectionKey.getState(state)) return null;
            return DecorationSet.create(state.doc, [Decoration.inline(from, to, { class: 'selection-mark' })]);
          },
          handleDOMEvents: {
            blur(view) {
              view.dispatch(view.state.tr.setMeta(blurredSelectionKey, true).setMeta('addToHistory', false));
              return false;
            },
            focus(view) {
              view.dispatch(view.state.tr.setMeta(blurredSelectionKey, false).setMeta('addToHistory', false));
              return false;
            },
          },
        },
      }),
    ];
  },
});
