/** The editor screen of an article with comments, on a fake server the test can change as it goes. */
import { screen } from '@testing-library/react';

import type { CommentList } from '@/api/comments';
import type { OpenedDocument, StoredDocument } from '@/api/articles';
import { comment as commentMark, doc, paragraph, text } from '@/editor/testing';
import type { DocumentJSON } from '@/editor';

import { claimList } from './claims';
import { FakeCommentServer, commentList } from './comments';
import { connection } from './connections';
import { fakeEventSource, noContent, type FakeStream, type RecordedRequest } from './backend';
import { FakeReviewServer, reviewState } from './review';
import { FakeRevisionServer, revisionState } from './revision';
import type { ReviewState } from '@/api/review';
import type { RevisionState } from '@/api/revision';
import { OPENED, articleBackend, openEditor, type Save } from './editorScreen';
import { source } from './sources';

const INTRO = 'We moved the suite. 6 of 10 tests passed. A decent first result.';
const NEXT = 'The old index passed 8 of 10.';

/** An article of two paragraphs, with the first sentence of the first marked as comment `m-1` and the second paragraph as `m-2`. */
export function commentedArticle(marked: { first?: boolean; second?: boolean } = { first: true }): OpenedDocument {
  const document: DocumentJSON = doc(
    paragraph('intro', ...(marked.first ? [text('We moved the suite.', commentMark('m-1')), text(INTRO.slice(19))] : [text(INTRO)])),
    paragraph('next', marked.second ? text(NEXT, commentMark('m-2')) : text(NEXT)),
  );
  return { ...OPENED, document: document as unknown as StoredDocument };
}

export interface CommentsScreen {
  server: FakeCommentServer;
  /** The server's side of revising the whole article. */
  revisions: FakeRevisionServer;
  /** The server's side of the editor's review. */
  reviews: FakeReviewServer;
  stream: FakeStream;
  backend: ReturnType<typeof articleBackend>;
}

interface Setup {
  article?: OpenedDocument;
  /** The server's answer to a save of the article; the default saves it as the next revision. */
  save?: Save;
  list?: CommentList;
  /** Answers to a start of writing edits; the default starts job `job-edit-1`. */
  fix?: (request: RecordedRequest) => unknown;
  /** Where revising the whole article stands when the page opens. */
  revision?: Partial<RevisionState>;
  /** Answers to a start of a revision; the default starts job `job-rev-1`. */
  revise?: (request: RecordedRequest) => unknown;
  /** Where the editor's review stands when the page opens. */
  review?: Partial<ReviewState>;
  /** Answers to a start of a review; the default starts job `job-review-1`. */
  startReview?: (request: RecordedRequest) => unknown;
  connected?: boolean;
  extra?: Parameters<typeof articleBackend>[1];
}

export const STARTED = () => new Response(JSON.stringify({ job_id: 'job-edit-1' }), { status: 202 });
export const REVISION_STARTED = () => new Response(JSON.stringify({ job_id: 'job-rev-1' }), { status: 202 });
export const REVIEW_STARTED = () => new Response(JSON.stringify({ job_id: 'job-review-1' }), { status: 202 });

/** Opens the editor of an article whose comments the test's server holds. */
export async function openWithComments({
  article = commentedArticle(),
  save,
  list = commentList(),
  fix = STARTED,
  revision = {},
  revise = REVISION_STARTED,
  review = {},
  startReview = REVIEW_STARTED,
  connected = true,
  extra = {},
}: Setup = {}): Promise<CommentsScreen> {
  const server = new FakeCommentServer(structuredClone(list));
  const revisions = new FakeRevisionServer(server, revisionState(revision));
  const reviews = new FakeReviewServer(reviewState(review));
  const stream = fakeEventSource();
  const backend = articleBackend(
    save,
    {
      '/projects/p-1/articles/a-1/comments': () => structuredClone(server.list),
      '/projects/p-1/articles/a-1/comments/fix': (request: RecordedRequest) => (request.method === 'POST' ? fix(request) : noContent()),
      '/projects/p-1/articles/a-1/comments/*': (request: RecordedRequest) => {
        const id = request.path.split('/').pop() ?? '';
        if (request.method === 'DELETE') {
          server.remove(id);
          return noContent();
        }
        const { status, comment: saved } = server.save(id, request.body as Parameters<typeof server.save>[1]);
        return new Response(JSON.stringify(saved), { status });
      },
      '/projects/p-1/articles/a-1/revision': (request: RecordedRequest) => {
        if (request.method === 'POST') return revise(request);
        if (request.method === 'DELETE') return noContent();
        return structuredClone(revisions.state);
      },
      '/projects/p-1/articles/a-1/revision/decision': (request: RecordedRequest) => {
        const { job_id: jobId, decision } = request.body as { job_id: string; decision: 'accepted' | 'discarded' };
        const answer = revisions.decide(jobId, decision);
        if (answer.status !== 200) return new Response(JSON.stringify({ detail: (answer as { detail: string }).detail }), { status: answer.status });
        return (answer as { list: unknown }).list;
      },
      '/projects/p-1/articles/a-1/review': (request: RecordedRequest) => {
        if (request.method === 'POST') return startReview(request);
        if (request.method === 'DELETE') return noContent();
        return structuredClone(reviews.state);
      },
      '/projects/p-1/articles/a-1/review/notes/*': (request: RecordedRequest) => {
        const answer = reviews.decide(request.path.split('/')[7] ?? '', request.body as Parameters<typeof reviews.decide>[1]);
        return 'note' in answer ? answer.note : new Response(JSON.stringify({ detail: answer.detail }), { status: answer.status });
      },
      '/projects/p-1/articles/a-1/proposals/decisions': (request: RecordedRequest) =>
        server.decide((request.body as { decisions: { proposal_id: string; decision: string }[] }).decisions),
      '/projects/p-1/articles/a-1/claims': claimList([]),
      '/projects/p-1/articles/a-1/claims/check': () => new Response(JSON.stringify({ job_id: 'job-check-1' }), { status: 202 }),
      '/projects/p-1/sources': [source()],
      '/settings/model-connection': { connection: connected ? connection() : null },
      ...extra,
    },
    article,
  );
  await openEditor();
  return { server, revisions, reviews, stream, backend };
}

export const commentsTab = () => screen.findByRole('tab', { name: /^Comments/ });
