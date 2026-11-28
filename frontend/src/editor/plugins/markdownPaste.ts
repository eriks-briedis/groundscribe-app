/**
 * Pasting a Markdown draft.
 *
 * Plain text that is clearly a Markdown document is read with the same parser
 * as an import, instead of landing as paragraphs full of `#` and `-`.
 */
import { Extension } from '@tiptap/core';
import { Slice } from '@tiptap/pm/model';
import { Plugin, PluginKey } from '@tiptap/pm/state';

import { markdownToDocument } from '../markdown';

const HEADING_LINE = /^#{1,6} \S/;
const FENCE_LINE = /^(?:```|~~~)/;
const LIST_ITEM_LINE = /^\s*(?:[-*+]|\d+[.)]) \S/;

/**
 * Only decides whether to hand the text to the parser: several lines, with a
 * heading, a code fence, or at least two list items among them.
 */
export function looksLikeMarkdown(text: string): boolean {
  const lines = text.split('\n');
  if (lines.length < 2) return false;
  return (
    lines.some((line) => HEADING_LINE.test(line) || FENCE_LINE.test(line)) ||
    lines.filter((line) => LIST_ITEM_LINE.test(line)).length >= 2
  );
}

export const MarkdownPaste = Extension.create({
  name: 'markdownPaste',

  addProseMirrorPlugins() {
    return [
      new Plugin({
        key: new PluginKey('markdownPaste'),
        props: {
          handlePaste(view, event) {
            const clipboard = event.clipboardData;
            const text = clipboard?.getData('text/plain') ?? '';
            // Rich content already has structure; inside code, text stays literal.
            if (clipboard?.getData('text/html') || view.state.selection.$from.parent.type.spec.code) return false;
            if (!looksLikeMarkdown(text)) return false;

            const pasted = view.state.schema.nodeFromJSON(markdownToDocument(text));
            const transaction = view.state.tr.replaceSelection(new Slice(pasted.content, 0, 0));
            view.dispatch(transaction.scrollIntoView().setMeta('paste', true).setMeta('uiEvent', 'paste'));
            return true;
          },
        },
      }),
    ];
  },
});
