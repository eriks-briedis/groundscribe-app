/**
 * The draft of an article, from its start in the background to its place in the editor.
 *
 * A draft is followed while it is written. When it is done it goes into an
 * empty article at once, as one step the writer can undo; into an article that
 * has text it is only offered, and the writer chooses. A draft that finished
 * while this tab was closed is offered the same way, once.
 */
import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';

import type { ArticleRef, StoredDocument } from '@/api/articles';
import { ApiError } from '@/api/client';
import { cancelDraft, getDraft, type FinishedDraft } from '@/api/draft';
import { markdownToDocument, type EditorHandle } from '@/editor';

import { isEmptyArticle } from '../../sources/emptyArticle';
import type { ArticleClaimsState } from '../claims/useArticleClaims';
import { useCheckpoint } from '../useCheckpoint';
import type { DocumentSaving } from '../useDocumentSaving';

import { handledDraft, rememberHandledDraft } from './handledDraft';
import { useDraftStream, type DraftEnd, type DraftResult } from './useDraftStream';

/** A draft that finished longer ago than this is not offered when the editor opens. */
export const OFFER_WINDOW_MS = 24 * 60 * 60 * 1000;

/** A draft that is finished and waits for the writer to choose what happens to it. */
export interface ReadyDraft {
  jobId: string;
  markdown: string;
  words: number;
}

export type DraftNotice =
  | ({ kind: 'ready' } & ReadyDraft)
  | { kind: 'placed'; how: 'empty' | 'replaced' | 'added'; words: number; jobId: string }
  | { kind: 'failed'; message: string; jobId: string };

export interface ArticleDraft {
  running: boolean;
  /** The text that has arrived so far. */
  text: string;
  words: number;
  /** A request to stop the draft is out. */
  stopping: boolean;
  /** Why the draft could not be stopped. */
  problem: string | null;
  notice: DraftNotice | null;
  /** The draft has something on screen: the panel while it is written, or a notice after. */
  showing: boolean;
  /** True while a draft is being put into the article. */
  placing: boolean;
  stop: () => Promise<void>;
  replace: () => Promise<void>;
  addBelow: () => Promise<void>;
  discard: () => void;
  dismiss: () => void;
}

interface Inputs {
  editor: RefObject<EditorHandle | null>;
  saving: DocumentSaving;
  claims: ArticleClaimsState;
}

const readyFrom = (jobId: string, result: DraftResult): ReadyDraft => ({
  jobId,
  markdown: result.markdown,
  words: result.words,
});

function readyFromLast(last: FinishedDraft): ReadyDraft | null {
  if (last.markdown === null) return null;
  return { jobId: last.job_id, markdown: last.markdown, words: last.words };
}

const isRecent = (finishedAt: string) => Date.now() - Date.parse(finishedAt) < OFFER_WINDOW_MS;

/** The text of a finished draft, asked for when its stream was missed. */
async function readyFromServer(article: ArticleRef, jobId: string): Promise<ReadyDraft | null> {
  try {
    const { last } = await getDraft(article);
    return last !== null && last.job_id === jobId ? readyFromLast(last) : null;
  } catch {
    return null;
  }
}

/** What the editor says about a draft it finds when it opens, and remembers that it said it. */
function noticeForFound(article: ArticleRef, last: FinishedDraft): DraftNotice | null {
  if (last.error !== null) {
    rememberHandledDraft(article.articleId, last.job_id);
    return { kind: 'failed', message: last.error, jobId: last.job_id };
  }
  const ready = readyFromLast(last);
  return ready === null ? null : { kind: 'ready', ...ready };
}

export function useDraft(article: ArticleRef, { editor, saving, claims }: Inputs): ArticleDraft {
  const [notice, setNotice] = useState<DraftNotice | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [stopping, setStopping] = useState(false);
  const [placing, setPlacing] = useState(false);
  // A second click arrives before the first one has re-rendered the buttons as disabled.
  const placingNow = useRef(false);
  const { checkpoint, checkClaims } = useCheckpoint(saving, claims);

  const place = useCallback(
    async (how: 'empty' | 'replaced' | 'added', draft: ReadyDraft) => {
      const handle = editor.current;
      if (handle === null || placingNow.current) return;
      placingNow.current = true;
      setPlacing(true);
      rememberHandledDraft(article.articleId, draft.jobId);
      try {
        // The text that is replaced stays in the version history.
        if (how === 'replaced') await checkpoint();
        // A model's draft has no tables: a pipe table in it stays text, which the check of claims reads.
        const document = markdownToDocument(draft.markdown, { readTables: false });
        if (how === 'added') handle.appendDocument(document);
        else handle.setDocument(document, { history: 'undoable' });
        setNotice({ kind: 'placed', how, words: draft.words, jobId: draft.jobId });
        await checkpoint();
        await checkClaims();
      } finally {
        placingNow.current = false;
        setPlacing(false);
      }
    },
    [editor, article, checkpoint, checkClaims],
  );

  const finish = useCallback(
    async (jobId: string, result: DraftResult | null) => {
      const ready = result !== null ? readyFrom(jobId, result) : await readyFromServer(article, jobId);
      const handle = editor.current;
      if (handle === null) return;
      if (ready === null) {
        setNotice({ kind: 'failed', message: 'The draft was written, but its text could not be read back.', jobId });
        return;
      }
      if (isEmptyArticle(handle.getDocument() as unknown as StoredDocument)) await place('empty', ready);
      else setNotice({ kind: 'ready', ...ready });
    },
    [editor, article, place],
  );

  const ended = useCallback(
    (end: DraftEnd) => {
      if (end.kind === 'succeeded') void finish(end.jobId, end.result);
      else if (end.kind === 'failed') {
        rememberHandledDraft(article.articleId, end.jobId);
        setNotice({ kind: 'failed', message: end.message, jobId: end.jobId });
      }
    },
    [finish, article],
  );

  const stream = useDraftStream(ended);
  const { follow, release } = stream;

  // The state of the draft when the editor opens: one being written is followed, one that finished unseen is offered.
  useEffect(() => {
    let current = true;
    getDraft(article).then(
      ({ running_job_id: running, last }) => {
        if (!current) return;
        if (running !== null) follow(running);
        else if (last !== null && last.job_id !== handledDraft(article.articleId) && isRecent(last.finished_at)) setNotice(noticeForFound(article, last));
      },
      // The editor works without it: a draft is something extra.
      () => undefined,
    );
    return () => {
      current = false;
    };
  }, [article, follow]);

  const stop = async () => {
    setStopping(true);
    setProblem(null);
    try {
      await cancelDraft(article);
      release();
      // The Stop button went with the panel it was in.
      editor.current?.focus();
    } catch (failure) {
      setProblem(failure instanceof ApiError ? failure.detail : 'The draft could not be stopped. Try again.');
    } finally {
      setStopping(false);
    }
  };

  const choose = (how: 'replaced' | 'added') => async () => {
    if (notice?.kind !== 'ready') return;
    await place(how, notice);
    // The buttons that were pressed went with the notice, and the text is there to be read and worked on.
    editor.current?.focus();
  };

  const discard = () => {
    if (notice?.kind !== 'ready') return;
    rememberHandledDraft(article.articleId, notice.jobId);
    setNotice(null);
    editor.current?.focus();
  };

  return {
    running: stream.running,
    text: stream.text,
    words: stream.words,
    stopping,
    problem,
    notice,
    showing: stream.running || notice !== null,
    placing,
    stop,
    replace: choose('replaced'),
    addBelow: choose('added'),
    discard,
    dismiss: () => {
      setNotice(null);
      editor.current?.focus();
    },
  };
}
