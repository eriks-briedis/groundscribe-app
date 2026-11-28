/** The article from the mock-ups, with one claim in each state and two comments. */
import type { DocumentJSON, EditorClaimState, EditorComment, MarkJSON, NodeJSON } from '@/editor';

const text = (value: string, ...marks: MarkJSON[]): NodeJSON =>
  marks.length > 0 ? { type: 'text', text: value, marks } : { type: 'text', text: value };
const claim = (claimId: string): MarkJSON => ({ type: 'claim', attrs: { claimId } });
const comment = (commentId: string): MarkJSON => ({ type: 'comment', attrs: { commentId } });
const paragraph = (id: string, ...content: NodeJSON[]): NodeJSON => ({ type: 'paragraph', attrs: { id }, content });

export const SAMPLE_DOCUMENT: DocumentJSON = {
  type: 'doc',
  content: [
    { type: 'heading', attrs: { id: 'sample-title', level: 1 }, content: [text('Notes on a failed retrieval eval')] },
    paragraph(
      'sample-intro',
      text('We moved the retrieval suite to the new index last week. ', comment('comment-1')),
      text('6 of 10 tests passed', comment('comment-1'), claim('claim-passed')),
      text('. I read that as a decent first result and moved on.', comment('comment-1')),
    ),
    paragraph(
      'sample-failures',
      text('The four failures were Q3, Q5, Q8 and Q9, and all four are multi-hop questions', claim('claim-failures')),
      text('. That is the only kind of question our users struggle with. '),
      text('The reranker was switched off for this run', comment('comment-2'), claim('claim-reranker')),
      text(', so I assumed the gap would close once it came back.', comment('comment-2')),
    ),
    paragraph(
      'sample-comparison',
      text('For comparison, '),
      text('the old index passed 8 of 10 on the same suite', claim('claim-old-index')),
      text('. '),
      text('Latency stayed under 200 ms at the 95th percentile', claim('claim-latency')),
      text(', so speed was never the problem.'),
    ),
    { type: 'heading', attrs: { id: 'sample-heading', level: 2 }, content: [text('What went wrong')] },
    paragraph(
      'sample-wrong',
      text('A pass rate treats every question as equal. Ours are not. '),
      text('Each chunk was 512 tokens with no overlap', claim('claim-chunks')),
      text(', and a multi-hop answer usually sits across two chunks. The suite counted the easy wins and hid four failures of the same kind.'),
    ),
  ],
};

export const SAMPLE_CLAIM_STATES: Record<string, EditorClaimState> = {
  'claim-passed': 'evidence',
  'claim-failures': 'resolved',
  'claim-reranker': 'contradicted',
  'claim-old-index': 'recheck',
  'claim-latency': 'unsupported',
  'claim-chunks': 'unchecked',
};

export const SAMPLE_COMMENTS: EditorComment[] = [
  { id: 'comment-1', number: 1, status: 'pending' },
  { id: 'comment-2', number: 2, status: 'pending' },
];

export const SAMPLE_FOOTNOTES: Record<string, string> = {
  'claim-passed': 'eval-run-notes.md, "Results"',
  'claim-old-index': 'retrieval-results.csv, row 2',
};

export const SAMPLE_COMMENT_TEXTS: Record<string, string> = {
  'comment-1': 'Lead with what went wrong.',
  'comment-2': 'Cut this in half without losing the qualification.',
};
