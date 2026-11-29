/**
 * How annotations look, and what clicking them does.
 *
 * The document only says where an annotation is. Its state comes from
 * outside (`AnnotationPresentation`) and is drawn with decorations, so a
 * finished check or a changed comment status repaints without touching the
 * document, its history or its saved form.
 *
 * A claim never shows its state by colour alone: the underline style differs
 * per state and a labelled icon follows the claim. A comment is a highlight
 * followed by its number.
 */
import { Extension } from '@tiptap/core';
import type { Node as ProseMirrorNode } from '@tiptap/pm/model';
import { Plugin, PluginKey, TextSelection, type EditorState } from '@tiptap/pm/state';
import { Decoration, DecorationSet } from '@tiptap/pm/view';

import { ANNOTATION_DOM_ATTRIBUTE } from '../schema/annotations';
import type { AnnotationKind, EditorClaimState, EditorComment } from '../types';
import { claimIconElement } from './claimIcons';

export interface AnnotationPresentation {
  claimStates: Readonly<Record<string, EditorClaimState>>;
  selectedClaimId: string | null;
  /** The comment whose text is highlighted, because its card was chosen. */
  selectedCommentId: string | null;
  comments: readonly EditorComment[];
}

export interface AnnotationViewOptions {
  initial: AnnotationPresentation;
  onClaimClick: (claimId: string) => void;
  onCommentClick: (commentId: string) => void;
  /**
   * The author opened, from the keyboard, the card of the annotation at the caret. The click callback has been
   * called for it already; this says it was asked for without a pointer, so that focus can follow it to the card.
   */
  onAnnotationOpen?: (kind: AnnotationKind, id: string) => void;
}

interface ViewState {
  presentation: AnnotationPresentation;
  decorations: DecorationSet;
}

const annotationViewKey = new PluginKey<ViewState>('annotationView');

interface ClaimEnd {
  pos: number;
  state: EditorClaimState;
  /** The class of the comment highlight the claim ends inside, so the icon does not leave a gap in it. */
  commentClass: string;
}

function claimIcon(claimId: string, { state, commentClass }: ClaimEnd): HTMLElement {
  const icon = document.createElement('span');
  icon.className = `claim-icon claim-icon--${state} ${commentClass}`.trim();
  icon.setAttribute(ANNOTATION_DOM_ATTRIBUTE.claim, claimId);
  icon.contentEditable = 'false';
  icon.append(claimIconElement(state));
  return icon;
}

function commentBadge(comment: EditorComment): HTMLElement {
  const badge = document.createElement('span');
  badge.className = `comment-badge comment-badge--${comment.status}`;
  badge.setAttribute(ANNOTATION_DOM_ATTRIBUTE.comment, comment.id);
  badge.setAttribute('role', 'img');
  badge.setAttribute('aria-label', `Comment ${comment.number}`);
  badge.contentEditable = 'false';
  badge.textContent = String(comment.number);
  return badge;
}

function decorate(doc: ProseMirrorNode, presentation: AnnotationPresentation): DecorationSet {
  const comments = new Map(presentation.comments.map((comment) => [comment.id, comment]));
  const decorations: Decoration[] = [];
  const claimEnds = new Map<string, ClaimEnd>();
  const commentEnds = new Map<string, number>();

  doc.descendants((node, pos) => {
    if (!node.isInline) return true;
    const end = pos + node.nodeSize;
    const commentClasses: string[] = [];
    for (const mark of node.marks) {
      const comment = mark.type.name === 'comment' ? comments.get(mark.attrs.commentId as string) : undefined;
      if (!comment) continue;
      const chosen = comment.id === presentation.selectedCommentId ? ' comment-mark--selected' : '';
      commentClasses.push(`comment-mark comment-mark--${comment.status}${chosen}`);
      commentEnds.set(comment.id, end);
    }
    const commentClass = commentClasses[0] ?? '';
    if (commentClass) decorations.push(Decoration.inline(pos, end, { class: commentClass }));

    const claimId = node.marks.find((mark) => mark.type.name === 'claim')?.attrs.claimId as string | undefined;
    if (claimId !== undefined) {
      const state = presentation.claimStates[claimId] ?? 'unchecked';
      const selected = claimId === presentation.selectedClaimId ? ' claim--selected' : '';
      decorations.push(Decoration.inline(pos, end, { class: `claim claim--${state}${selected}` }));
      claimEnds.set(claimId, { pos: end, state, commentClass });
    }
    return false;
  });

  // Widgets sit before the cursor position they share, so text typed at the
  // end of an annotation appears after its icon. The icon comes before the badge.
  for (const [claimId, end] of claimEnds) {
    decorations.push(
      Decoration.widget(end.pos, () => claimIcon(claimId, end), {
        side: -2,
        marks: [],
        ignoreSelection: true,
        key: `claim:${claimId}:${end.state}:${end.commentClass}`,
      }),
    );
  }
  for (const [commentId, pos] of commentEnds) {
    const comment = comments.get(commentId);
    if (!comment) continue;
    decorations.push(
      Decoration.widget(pos, () => commentBadge(comment), {
        side: -1,
        marks: [],
        ignoreSelection: true,
        key: `comment:${commentId}:${comment.number}:${comment.status}`,
      }),
    );
  }
  return DecorationSet.create(doc, decorations);
}

/** A transaction carrying this repaints the annotations; the document is not changed. */
export function presentAnnotations(state: EditorState, presentation: AnnotationPresentation) {
  return state.tr.setMeta(annotationViewKey, presentation).setMeta('addToHistory', false);
}

/** What the annotations are drawn with now, or `null` in a state without this plugin. */
export function currentPresentation(state: EditorState): AnnotationPresentation | null {
  return annotationViewKey.getState(state)?.presentation ?? null;
}

interface AnnotationAt {
  kind: AnnotationKind;
  id: string;
}

/** The annotation an element belongs to. Text that is both a claim and commented counts as the claim. */
function annotationOfElement(target: EventTarget | null): AnnotationAt | null {
  if (!(target instanceof Element)) return null;
  for (const kind of ['claim', 'comment'] as const) {
    const id = target.closest(`[${ANNOTATION_DOM_ATTRIBUTE[kind]}]`)?.getAttribute(ANNOTATION_DOM_ATTRIBUTE[kind]);
    if (id) return { kind, id };
  }
  return null;
}

function annotationsOfNode(node: ProseMirrorNode | null | undefined): AnnotationAt[] {
  return (node?.marks ?? []).flatMap((mark): AnnotationAt[] => {
    if (mark.type.name === 'claim') return [{ kind: 'claim', id: mark.attrs.claimId as string }];
    if (mark.type.name === 'comment') return [{ kind: 'comment', id: mark.attrs.commentId as string }];
    return [];
  });
}

/** The annotation at the caret: the text after it first, then the text before; a claim before a comment. */
function annotationAtCaret(state: EditorState): AnnotationAt | null {
  const { $from } = state.selection;
  const candidates = [...annotationsOfNode($from.nodeAfter), ...annotationsOfNode($from.nodeBefore)];
  return candidates.find(({ kind }) => kind === 'claim') ?? candidates[0] ?? null;
}

/** Where each annotation's text starts, in document order. */
function annotationStarts(doc: ProseMirrorNode): number[] {
  const seen = new Set<string>();
  const starts: number[] = [];
  doc.descendants((node, pos) => {
    for (const { kind, id } of annotationsOfNode(node)) {
      if (seen.has(`${kind}:${id}`)) continue;
      seen.add(`${kind}:${id}`);
      if (starts[starts.length - 1] !== pos) starts.push(pos);
    }
    return !node.isInline;
  });
  return starts;
}

function reporter(options: AnnotationViewOptions) {
  return ({ kind, id }: AnnotationAt) => (kind === 'claim' ? options.onClaimClick(id) : options.onCommentClick(id));
}

export const AnnotationView = Extension.create<AnnotationViewOptions>({
  name: 'annotationView',

  addProseMirrorPlugins() {
    const { options } = this;
    const report = reporter(options);

    return [
      new Plugin<ViewState>({
        key: annotationViewKey,
        state: {
          init: (_config, state) => ({
            presentation: options.initial,
            decorations: decorate(state.doc, options.initial),
          }),
          apply(transaction, previous) {
            const presentation = (transaction.getMeta(annotationViewKey) as AnnotationPresentation | undefined) ?? previous.presentation;
            if (presentation === previous.presentation && !transaction.docChanged) return previous;
            return { presentation, decorations: decorate(transaction.doc, presentation) };
          },
        },
        props: {
          decorations: (state) => annotationViewKey.getState(state)?.decorations,
          // A plain DOM listener, so it also works when the editor is read-only.
          // It does not claim the event: the click still places the caret.
          handleDOMEvents: {
            click(_view, event) {
              const annotation = annotationOfElement(event.target);
              if (annotation) report(annotation);
              return false;
            },
          },
        },
      }),
    ];
  },

  addKeyboardShortcuts() {
    const report = reporter(this.options);
    const step = (direction: 1 | -1) => () => {
      const { state, view } = this.editor;
      const starts = annotationStarts(state.doc);
      const { from } = state.selection;
      const ahead = direction === 1 ? starts.find((pos) => pos > from) : [...starts].reverse().find((pos) => pos < from);
      const target = ahead ?? (direction === 1 ? starts[0] : starts[starts.length - 1]);
      if (target === undefined) return false;
      view.dispatch(state.tr.setSelection(TextSelection.create(state.doc, target)).scrollIntoView());
      return true;
    };

    return {
      F8: step(1),
      'Shift-F8': step(-1),
      'Alt-Enter': () => {
        const annotation = annotationAtCaret(this.editor.state);
        if (!annotation) return false;
        report(annotation);
        this.options.onAnnotationOpen?.(annotation.kind, annotation.id);
        return true;
      },
    };
  },
});
