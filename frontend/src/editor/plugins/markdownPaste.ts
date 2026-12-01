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
import { cellAt } from '../tableModel';

const HEADING_LINE = /^#{1,6} \S/;
const FENCE_LINE = /^(?:```|~~~)/;
const LIST_ITEM_LINE = /^\s*(?:[-*+]|\d+[.)]) \S/;
const DELIMITER_CELL = /^\s*:?-+:?\s*$/;

/** The row of a pipe table that says how its columns are aligned: dashes and colons between pipes, in at least two cells. */
function isTableDelimiterLine(line: string): boolean {
  const cells = line.trim().split('|');
  if (cells[0] === '') cells.shift();
  if (cells[cells.length - 1] === '') cells.pop();
  return cells.length >= 2 && cells.every((cell) => DELIMITER_CELL.test(cell));
}

/**
 * Only decides whether to hand the text to the parser: several lines, with a
 * heading, a code fence, the delimiter row of a table, or at least two list items among them.
 */
export function looksLikeMarkdown(text: string): boolean {
  const lines = text.split('\n');
  if (lines.length < 2) return false;
  return (
    lines.some((line) => HEADING_LINE.test(line) || FENCE_LINE.test(line) || isTableDelimiterLine(line)) ||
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
            const { $from } = view.state.selection;
            // Rich content already has structure; inside code, text stays literal, and a cell holds nothing but its text.
            if (clipboard?.getData('text/html') || $from.parent.type.spec.code || cellAt($from)) return false;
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
