/**
 * What happens to annotations on pasted content.
 *
 * An annotation id means one thing in one place. Pasting a copy of annotated
 * text while the original is still in the document would duplicate the id, so
 * the copy arrives without that mark. After a cut the id is gone from the
 * document, so pasting is a move and the mark is kept.
 */
import { Extension } from '@tiptap/core';
import { Fragment, Slice, type Mark, type Node as ProseMirrorNode } from '@tiptap/pm/model';
import { Plugin, PluginKey } from '@tiptap/pm/state';

import { ANNOTATION_ID_ATTRIBUTE } from '../schema/annotations';
import type { AnnotationKind } from '../types';

function annotationKey(mark: Mark): string | null {
  const attribute = ANNOTATION_ID_ATTRIBUTE[mark.type.name as AnnotationKind] as string | undefined;
  return attribute ? `${mark.type.name}:${mark.attrs[attribute] as string}` : null;
}

/** The annotations present outside the range the paste is about to replace. */
function annotationsOutside(doc: ProseMirrorNode, from: number, to: number): Set<string> {
  const keys = new Set<string>();
  doc.descendants((node, pos) => {
    if (!node.isInline) return true;
    if (pos >= from && pos + node.nodeSize <= to) return false;
    for (const mark of node.marks) {
      const key = annotationKey(mark);
      if (key) keys.add(key);
    }
    return false;
  });
  return keys;
}

function withoutMarks(fragment: Fragment, taken: ReadonlySet<string>): Fragment {
  const children: ProseMirrorNode[] = [];
  fragment.forEach((node) => {
    const kept = node.marks.filter((mark) => !taken.has(annotationKey(mark) ?? ''));
    const marked = kept.length === node.marks.length ? node : node.mark(kept);
    children.push(marked.isText ? marked : marked.copy(withoutMarks(marked.content, taken)));
  });
  return Fragment.fromArray(children);
}

export const AnnotationPaste = Extension.create({
  name: 'annotationPaste',

  addProseMirrorPlugins() {
    return [
      new Plugin({
        key: new PluginKey('annotationPaste'),
        props: {
          transformPasted(slice, view) {
            // Dragging text to a new place inside the editor is a move too.
            if (view.dragging?.move) return slice;
            const { from, to } = view.state.selection;
            const taken = annotationsOutside(view.state.doc, from, to);
            if (taken.size === 0) return slice;
            return new Slice(withoutMarks(slice.content, taken), slice.openStart, slice.openEnd);
          },
        },
      }),
    ];
  },
});
