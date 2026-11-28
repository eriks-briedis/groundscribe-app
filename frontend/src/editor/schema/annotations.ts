/**
 * Annotation marks carry an id and nothing else.
 *
 * What a claim's state is, or what a comment says, lives outside the document
 * and is drawn with decorations. The mark only says "this text is annotation
 * X", so it travels with the text through cut, paste and reformatting.
 */
import { Mark } from '@tiptap/core';

import type { AnnotationKind } from '../types';

export const ANNOTATION_ID_ATTRIBUTE: Record<AnnotationKind, string> = {
  claim: 'claimId',
  comment: 'commentId',
};

export const ANNOTATION_DOM_ATTRIBUTE: Record<AnnotationKind, string> = {
  claim: 'data-claim-id',
  comment: 'data-comment-id',
};

function annotationMark(kind: AnnotationKind, excludes: string) {
  const attribute = ANNOTATION_ID_ATTRIBUTE[kind];
  const domAttribute = ANNOTATION_DOM_ATTRIBUTE[kind];

  return Mark.create({
    name: kind,
    // Typing at either edge does not extend the annotation.
    inclusive: false,
    excludes,

    addAttributes() {
      return {
        [attribute]: {
          default: null,
          parseHTML: (element) => element.getAttribute(domAttribute),
          renderHTML: (attributes) => ({ [domAttribute]: attributes[attribute] as string }),
        },
      };
    },

    parseHTML() {
      return [{ tag: `span[${domAttribute}]` }];
    },

    renderHTML({ HTMLAttributes }) {
      return ['span', HTMLAttributes, 0];
    },
  });
}

/** A claim replaces any other claim on the same text: claims do not overlap. */
export const Claim = annotationMark('claim', 'claim');

/** Comments exclude nothing, so several can sit on the same text. */
export const Comment = annotationMark('comment', '');
