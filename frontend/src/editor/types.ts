/**
 * The shapes the editor exchanges with the rest of the application.
 *
 * The canonical document is ProseMirror JSON; `docs/document-format.md`
 * describes it for readers in other languages.
 */
import type { ClaimState } from '@/ui/claimStates';

import type { Anchor } from './anchors';

export interface MarkJSON {
  type: string;
  attrs?: Record<string, unknown>;
}

export interface NodeJSON {
  type: string;
  attrs?: Record<string, unknown>;
  content?: NodeJSON[];
  marks?: MarkJSON[];
  text?: string;
}

export interface DocumentJSON extends NodeJSON {
  type: 'doc';
  content: NodeJSON[];
}

export type AnnotationKind = 'claim' | 'comment';

/** A finding the author has explicitly resolved keeps its mark but stops asking for attention. */
export type EditorClaimState = ClaimState | 'resolved';

export type CommentStatus = 'pending' | 'proposed' | 'applied';

export interface EditorComment {
  id: string;
  /** The number shown in the badge after the highlighted text. */
  number: number;
  status: CommentStatus;
}

/** What a proposed edit would replace: text in one block, or whole blocks. */
export type EditorProposalTarget =
  | { kind: 'range'; anchor: Anchor }
  | { kind: 'blocks'; blockIds: readonly string[]; quote: string };

/** An edit the author has been offered and has not decided on yet. It is drawn in the article; the document is not changed. */
export interface EditorProposal {
  id: string;
  /** The number of the comment it answers, which its controls name; `null` for a suggestion outside every comment. */
  number: number | null;
  target: EditorProposalTarget;
  /** Markdown. Empty means the text goes. */
  replacement: string;
}

export type ProposalChoice = 'accept' | 'reject';
