/** The editor core. Everything the rest of the application may use is exported here. */
export { Editor } from './Editor';
export type { EditorHandle, EditorProps, HistoryState } from './Editor';
export { EditorErrorBoundary } from './EditorErrorBoundary';
export type { EditorErrorBoundaryProps } from './EditorErrorBoundary';
export { EditorToolbar } from './toolbar/EditorToolbar';
export type { CommentPositions } from './useCommentPositions';
export type { EditorToolbarProps } from './toolbar/EditorToolbar';

export type {
  ApplyClaimsResult,
  ApplyRevisionResult,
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

export { compareDocuments } from './revisionDiff';
export type { AlignmentCounts, BlockAlignment, BlockUnit, DiffRow } from './revisionDiff';
export { diffWords } from './wordDiff';
export type { WordSegment } from './wordDiff';

export { documentFromJSON, documentToJSON } from './schema/schema';

export { MAX_TABLE_COLUMNS, MAX_TABLE_ROWS } from './schema/table';
export type { Alignment, TableOrigin } from './schema/table';
export { emptyParagraphJSON, tableJSON } from './tableDocument';
export type { TableDraft } from './tableDocument';
export type { FreshTable, TableUpdate } from './tableCommands';
export { describeRows } from './tableModel';

export type {
  AnnotationKind,
  CommentStatus,
  DocumentJSON,
  EditorClaimState,
  EditorComment,
  EditorEdit,
  EditorProposal,
  EditorProposalTarget,
  EditorTableLink,
  EditorTablePresentation,
  EditorTableState,
  MarkJSON,
  NodeJSON,
  ProposalChoice,
} from './types';
