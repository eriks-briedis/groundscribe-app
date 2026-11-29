/** The editor screen of an article with comments, on a fake server the test can change as it goes. */
import { screen } from '@testing-library/react';

import type { CommentList } from '@/api/comments';
import type { OpenedDocument, StoredDocument } from '@/api/projects';
import { comment as commentMark, doc, paragraph, text } from '@/editor/testing';
import type { DocumentJSON } from '@/editor';

import { claimList } from './claims';
import { FakeCommentServer, commentList } from './comments';
import { connection } from './connections';
import { fakeEventSource, noContent, type FakeStream, type RecordedRequest } from './backend';
import { OPENED, articleBackend, openEditor } from './editorScreen';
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
  stream: FakeStream;
  backend: ReturnType<typeof articleBackend>;
}

interface Setup {
  article?: OpenedDocument;
  list?: CommentList;
  /** Answers to a start of writing edits; the default starts job `job-edit-1`. */
  fix?: (request: RecordedRequest) => unknown;
  connected?: boolean;
  extra?: Parameters<typeof articleBackend>[1];
}

export const STARTED = () => new Response(JSON.stringify({ job_id: 'job-edit-1' }), { status: 202 });

/** Opens the editor of an article whose comments the test's server holds. */
export async function openWithComments({
  article = commentedArticle(),
  list = commentList(),
  fix = STARTED,
  connected = true,
  extra = {},
}: Setup = {}): Promise<CommentsScreen> {
  const server = new FakeCommentServer(structuredClone(list));
  const stream = fakeEventSource();
  const backend = articleBackend(
    undefined,
    {
      '/projects/p-1/comments': () => structuredClone(server.list),
      '/projects/p-1/comments/fix': (request: RecordedRequest) => (request.method === 'POST' ? fix(request) : noContent()),
      '/projects/p-1/proposals/decisions': (request: RecordedRequest) =>
        server.decide((request.body as { decisions: { proposal_id: string; decision: string }[] }).decisions),
      '/projects/p-1/claims': claimList([]),
      '/projects/p-1/claims/check': () => new Response(JSON.stringify({ job_id: 'job-check-1' }), { status: 202 }),
      '/projects/p-1/sources': [source()],
      '/settings/model-connection': { connection: connected ? connection() : null },
      ...extra,
    },
    article,
  );
  await openEditor();
  return { server, stream, backend };
}

export const commentsTab = () => screen.findByRole('tab', { name: /^Comments/ });
