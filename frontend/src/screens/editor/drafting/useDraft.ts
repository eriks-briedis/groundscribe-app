/**
 * The draft of an article, from its start in the background to its place in the editor.
 *
 * A draft is followed while it is written. When it is done it goes into an
 * empty article at once, as one step the writer can undo; into an article that
 * has text it is only offered, and the writer chooses. A draft that finished
 * while this tab was closed is offered the same way, once.
 */
import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';

import { ApiError } from '@/api/client';
import { cancelDraft, getDraft, type FinishedDraft } from '@/api/draft';
import type { StoredDocument } from '@/api/projects';
import { markdownToDocument, type EditorHandle } from '@/editor';

import { isEmptyArticle } from '../../sources/emptyArticle';
import type { ProjectClaimsState } from '../claims/useProjectClaims';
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
  sourcesCut: boolean;
}

export type DraftNotice =
  | ({ kind: 'ready' } & ReadyDraft)
  | { kind: 'placed'; how: 'empty' | 'replaced' | 'added'; words: number; sourcesCut: boolean }
  | { kind: 'failed'; message: string };

export interface ProjectDraft {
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
  claims: ProjectClaimsState;
}

const readyFrom = (jobId: string, result: DraftResult): ReadyDraft => ({
  jobId,
  markdown: result.markdown,
  words: result.words,
  sourcesCut: result.sourcesCut,
});

function readyFromLast(last: FinishedDraft): ReadyDraft | null {
  if (last.markdown === null) return null;
  return { jobId: last.job_id, markdown: last.markdown, words: last.words, sourcesCut: last.sources_cut };
}

const isRecent = (finishedAt: string) => Date.now() - Date.parse(finishedAt) < OFFER_WINDOW_MS;

/** The text of a finished draft, asked for when its stream was missed. */
async function readyFromServer(projectId: string, jobId: string): Promise<ReadyDraft | null> {
  try {
    const { last } = await getDraft(projectId);
    return last !== null && last.job_id === jobId ? readyFromLast(last) : null;
  } catch {
    return null;
  }
}

/** What the editor says about a draft it finds when it opens, and remembers that it said it. */
function noticeForFound(projectId: string, last: FinishedDraft): DraftNotice | null {
  if (last.error !== null) {
    rememberHandledDraft(projectId, last.job_id);
    return { kind: 'failed', message: last.error };
  }
  const ready = readyFromLast(last);
  return ready === null ? null : { kind: 'ready', ...ready };
}

export function useDraft(projectId: string, { editor, saving, claims }: Inputs): ProjectDraft {
  const [notice, setNotice] = useState<DraftNotice | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [stopping, setStopping] = useState(false);
  const [placing, setPlacing] = useState(false);
  // A second click arrives before the first one has re-rendered the buttons as disabled.
  const placingNow = useRef(false);
  const latest = useRef({ saving, claims });
  useEffect(() => {
    latest.current = { saving, claims };
  });

  /** Sends the text as it is now and leaves a kept version, waiting for the server for a few seconds at most. */
  const checkpoint = useCallback(async () => {
    const { saving: current } = latest.current;
    current.saveNow();
    await current.saveBeforeLeaving();
  }, []);

  /** A draft changes what the claims are about: with sources and a model connection, they are looked at again. */
  const checkClaims = useCallback(async () => {
    const { claims: current } = latest.current;
    if (current.canCheck) await current.checkNow();
  }, []);

  const place = useCallback(
    async (how: 'empty' | 'replaced' | 'added', draft: ReadyDraft) => {
      const handle = editor.current;
      if (handle === null || placingNow.current) return;
      placingNow.current = true;
      setPlacing(true);
      rememberHandledDraft(projectId, draft.jobId);
      try {
        // The text that is replaced stays in the version history.
        if (how === 'replaced') await checkpoint();
        const document = markdownToDocument(draft.markdown);
        if (how === 'added') handle.appendDocument(document);
        else handle.setDocument(document, { history: 'undoable' });
        setNotice({ kind: 'placed', how, words: draft.words, sourcesCut: draft.sourcesCut });
        await checkpoint();
        await checkClaims();
      } finally {
        placingNow.current = false;
        setPlacing(false);
      }
    },
    [editor, projectId, checkpoint, checkClaims],
  );

  const finish = useCallback(
    async (jobId: string, result: DraftResult | null) => {
      const ready = result !== null ? readyFrom(jobId, result) : await readyFromServer(projectId, jobId);
      const handle = editor.current;
      if (handle === null) return;
      if (ready === null) {
        setNotice({ kind: 'failed', message: 'The draft was written, but its text could not be read back.' });
        return;
      }
      if (isEmptyArticle(handle.getDocument() as unknown as StoredDocument)) await place('empty', ready);
      else setNotice({ kind: 'ready', ...ready });
    },
    [editor, projectId, place],
  );

  const ended = useCallback(
    (end: DraftEnd) => {
      if (end.kind === 'succeeded') void finish(end.jobId, end.result);
      else if (end.kind === 'failed') {
        rememberHandledDraft(projectId, end.jobId);
        setNotice({ kind: 'failed', message: end.message });
      }
    },
    [finish, projectId],
  );

  const stream = useDraftStream(ended);
  const { follow, release } = stream;

  // The state of the draft when the editor opens: one being written is followed, one that finished unseen is offered.
  useEffect(() => {
    let current = true;
    getDraft(projectId).then(
      ({ running_job_id: running, last }) => {
        if (!current) return;
        if (running !== null) follow(running);
        else if (last !== null && last.job_id !== handledDraft(projectId) && isRecent(last.finished_at)) setNotice(noticeForFound(projectId, last));
      },
      // The editor works without it: a draft is something extra.
      () => undefined,
    );
    return () => {
      current = false;
    };
  }, [projectId, follow]);

  const stop = async () => {
    setStopping(true);
    setProblem(null);
    try {
      await cancelDraft(projectId);
      release();
    } catch (failure) {
      setProblem(failure instanceof ApiError ? failure.detail : 'The draft could not be stopped. Try again.');
    } finally {
      setStopping(false);
    }
  };

  const choose = (how: 'replaced' | 'added') => async () => {
    if (notice?.kind === 'ready') await place(how, notice);
  };

  const discard = () => {
    if (notice?.kind !== 'ready') return;
    rememberHandledDraft(projectId, notice.jobId);
    setNotice(null);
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
    dismiss: () => setNotice(null),
  };
}
