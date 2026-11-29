/** Drafts and the briefs they came from, as the backend answers with them. */
import type { DraftBrief, DraftState, FinishedDraft } from '@/api/draft';

const MOMENT = '2026-03-01T10:00:00Z';

export const DRAFT_MARKDOWN = '# Notes on a failed retrieval eval\n\nThe pass rate hid the failure that mattered.\n\n[TODO: add the number of multi-hop questions]';

export function brief(overrides: Partial<DraftBrief> = {}): DraftBrief {
  return { pointers: 'The pass rate hid the failure.', notes: null, reader: null, length: 'medium', voice: null, source_ids: null, ...overrides };
}

/** A draft that succeeded. */
export function finishedDraft(overrides: Partial<FinishedDraft> = {}): FinishedDraft {
  return {
    job_id: 'job-draft-1',
    finished_at: MOMENT,
    brief: brief(),
    error: null,
    markdown: DRAFT_MARKDOWN,
    words: 42,
    sources_used: 1,
    sources_cut: false,
    ...overrides,
  };
}

/** A draft that stopped, with the server's sentence. */
export function failedDraft(error = 'The model connection refused the request.', overrides: Partial<FinishedDraft> = {}): FinishedDraft {
  return finishedDraft({ error, markdown: null, words: 0, sources_used: 0, ...overrides });
}

/** What the server answers when nothing is being written and nothing has been. */
export const NO_DRAFT: DraftState = { running_job_id: null, last: null };

export const draftState = (overrides: Partial<DraftState> = {}): DraftState => ({ ...NO_DRAFT, ...overrides });

/** A frame of a draft job's stream, as the backend sends it: the fields are under `payload`. */
export const delta = (text: string) => ({ event: 'draft.delta', data: { payload: { text } } });

export const done = (overrides: Record<string, unknown> = {}) => ({
  event: 'draft.done',
  data: { payload: { markdown: DRAFT_MARKDOWN, words: 42, sources_used: 1, sources_cut: false, ...overrides } },
});

/** The closing frame of a job. */
export const ended = (status: 'succeeded' | 'failed' | 'cancelled', error_message: string | null = null) => ({
  event: 'job.status',
  data: { status, terminal: true, error_message },
});
