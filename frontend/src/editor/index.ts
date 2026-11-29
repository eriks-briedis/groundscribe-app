/** The editor core. Everything the rest of the application may use is exported here. */
export { Editor } from './Editor';
export type { EditorHandle, EditorProps, HistoryState } from './Editor';
export { EditorErrorBoundary } from './EditorErrorBoundary';
export type { EditorErrorBoundaryProps } from './EditorErrorBoundary';
export { EditorToolbar } from './toolbar/EditorToolbar';
export type { EditorToolbarProps } from './toolbar/EditorToolbar';

export type {
  ApplyClaimsResult,
  ClaimPlacement,
  CommentScope,
  EditorSelection,
  ReplaceOptions,
  ReplaceResult,
  SetDocumentOptions,
} from './commands';

export { anchorFromRange, BLOCK_SEPARATOR, blockText, extractAnnotations, resolveAnchor } from './anchors';
export type { Anchor, AnchorResolution, ExtractedAnnotation, StaleReason } from './anchors';

export { countTodoMarkers, documentToMarkdown, markdownInlineText, markdownTextBlocks, markdownToDocument } from './markdown';
export type { MarkdownExportOptions } from './markdown';

export { documentFromJSON, documentToJSON } from './schema/schema';

export type {
  AnnotationKind,
  CommentStatus,
  DocumentJSON,
  EditorClaimState,
  EditorComment,
  EditorEdit,
  EditorProposal,
  EditorProposalTarget,
  MarkJSON,
  NodeJSON,
  ProposalChoice,
} from './types';
