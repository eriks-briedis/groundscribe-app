/**
 * What happens to ids on pasted and dropped content.
 *
 * An annotation id means one thing in one place, and a block id is what
 * anchors point at, so neither may be forged or duplicated from outside:
 *
 * - Ids are accepted only when this editor put them on the clipboard itself
 *   (copy, cut or the start of a drag). HTML from anywhere else keeps its
 *   text and formatting and loses its claim, comment and block ids, however
 *   closely it imitates this editor's markup.
 * - Pasting a copy of annotated text while the original is still in the
 *   document would duplicate the id, so the copy arrives without that mark.
 *   After a cut the id is gone from the document, so pasting is a move and
 *   the mark is kept. A drag moves, unless the copy key is held at the drop.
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

function blockKey(node: ProseMirrorNode): string | null {
  const id = node.attrs.id as string | null | undefined;
  return id ? `block:${id}` : null;
}

function isBlockKey(key: string): boolean {
  return key.startsWith('block:');
}

/** The annotations present outside the range the paste is about to remove. */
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

function collectIds(fragment: Fragment, into: Set<string>): void {
  fragment.descendants((node) => {
    for (const key of [blockKey(node), ...node.marks.map(annotationKey)]) {
      if (key) into.add(key);
    }
  });
}

/** The content with only the ids `keeps` accepts: other annotation marks are removed, other block ids cleared. */
function withIds(fragment: Fragment, keeps: (key: string) => boolean): Fragment {
  const children: ProseMirrorNode[] = [];
  fragment.forEach((node) => {
    const marks = node.marks.filter((mark) => {
      const key = annotationKey(mark);
      return key === null || keeps(key);
    });
    if (node.isText) {
      children.push(marks.length === node.marks.length ? node : node.mark(marks));
      return;
    }
    const block = blockKey(node);
    // A block left without an id is given a new one like any new block.
    const attrs = block && !keeps(block) ? { ...node.attrs, id: null } : node.attrs;
    children.push(node.type.create(attrs, withIds(node.content, keeps), marks));
  });
  return Fragment.fromArray(children);
}

/** Which drags copy. ProseMirror is told the same, so the two cannot disagree: Alt on macOS, Ctrl elsewhere. */
function dragCopies(event: MouseEvent): boolean {
  return /Mac/.test(navigator.platform) ? event.altKey : event.ctrlKey;
}

export const AnnotationPaste = Extension.create({
  name: 'annotationPaste',

  addProseMirrorPlugins() {
    // Every id this editor has put on the clipboard or into a drag.
    const handedOut = new Set<string>();

    return [
      new Plugin({
        key: new PluginKey('annotationPaste'),
        props: {
          dragCopies,
          handleDOMEvents: {
            // The copy key may be pressed after the drag began; what counts is the drop.
            drop(view, event) {
              if (view.dragging) view.dragging = { ...view.dragging, move: !dragCopies(event) };
              return false;
            },
          },
          transformCopied(slice) {
            collectIds(slice.content, handedOut);
            return slice;
          },
          transformPasted(slice, view) {
            const { doc, selection } = view.state;
            // A paste replaces the selection and a drag that moves deletes it;
            // a drag that copies removes nothing, so every id in the document is taken.
            const copyingDrag = view.dragging !== null && !view.dragging.move;
            const taken = annotationsOutside(doc, copyingDrag ? 0 : selection.from, copyingDrag ? 0 : selection.to);
            const keeps = (key: string) => handedOut.has(key) && (isBlockKey(key) || !taken.has(key));
            return new Slice(withIds(slice.content, keeps), slice.openStart, slice.openEnd);
          },
        },
      }),
    ];
  },
});
