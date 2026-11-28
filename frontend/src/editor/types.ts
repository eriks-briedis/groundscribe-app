/**
 * The shapes the editor exchanges with the rest of the application.
 *
 * The canonical document is ProseMirror JSON; `docs/document-format.md`
 * describes it for readers in other languages.
 */
import type { ClaimState } from '@/ui/claimStates';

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
