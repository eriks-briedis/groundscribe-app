/** Sources, their revisions and passages as the backend answers with them. */
import { act } from '@testing-library/react';

import type { Segment, Source, SourceDetail, SourceRevision } from '@/api/sources';

import { refusal, type RecordedRequest, type SentFile } from './backend';

const MOMENT = '2026-03-01T10:00:00Z';

export function sourceRevision(overrides: Partial<SourceRevision> = {}): SourceRevision {
  return {
    ordinal: 1,
    status: 'ready',
    status_detail: null,
    locator_kind: 'line',
    segment_count: 4,
    char_count: 180,
    size_bytes: 180,
    content_hash: 'c0ffee',
    origin_revision: null,
    origin_author: null,
    origin_recorded_at: null,
    created_at: MOMENT,
    extracted_at: MOMENT,
    job_id: null,
    ...overrides,
  };
}

export function source(overrides: Partial<Source> = {}): Source {
  return {
    id: 's-1',
    name: 'eval-run-notes.md',
    media_type: 'text/markdown',
    role: 'source',
    origin: null,
    created_at: MOMENT,
    updated_at: MOMENT,
    revision: sourceRevision(),
    ...overrides,
  };
}

/** A source that is still being read: its revision names the job to follow. */
export function readingSource(id: string, name: string, jobId = `job-${id}`): Source {
  return source({ id, name, revision: sourceRevision({ status: 'processing', job_id: jobId, extracted_at: null, segment_count: 0 }) });
}

/** The source with its revisions, newest first. */
export function detailOf(current: Source, ...earlier: SourceRevision[]): SourceDetail {
  return { ...current, used_by: [], revisions: [current.revision, ...earlier] };
}

/** A passage of a Markdown file, addressed by its lines. */
export function linePassage(ordinal: number, text: string, lineStart: number, lineEnd = lineStart): Segment {
  return {
    ordinal,
    kind: 'paragraph',
    text,
    locator: { line_start: lineStart, line_end: lineEnd },
    char_start: 0,
    char_end: text.length,
  };
}

/** Passages of a file that is 0-based throughout, as the backend numbers them. */
export function passages(count: number, from = 0): Segment[] {
  return Array.from({ length: count }, (_, index) => linePassage(from + index, `Passage ${from + index}.`, (from + index) * 2 + 1));
}

/** The answer to a request for a page of passages: `all`, cut the way the server cuts it. */
export function pagedSegments(all: readonly Segment[]) {
  return (request: RecordedRequest) => {
    const limit = Number(request.query.get('limit') ?? 200);
    const around = request.query.get('around');
    const offset = around === null ? Number(request.query.get('offset') ?? 0) : Math.max(0, Number(around) - Math.floor(limit / 2));
    return { total: all.length, segments: all.slice(offset, offset + limit) };
  };
}

export const created = (body: unknown) => new Response(JSON.stringify(body), { status: 201 });

interface HeldUpload {
  name: string;
  body: Record<string, unknown>;
  answer: (response: Response) => void;
}

/**
 * The route for `/projects/p-1/sources` when a test needs to say when each
 * upload is answered: reads answer with what was accepted so far, and an
 * upload waits until the test accepts or refuses it.
 */
export function heldUploads() {
  const held: HeldUpload[] = [];
  const stored: Source[] = [];
  const route = (request: RecordedRequest) => {
    if (request.method === 'GET') return stored;
    const body = request.body as Record<string, SentFile>;
    return new Promise<Response>((answer) => held.push({ name: body.file?.name ?? '', body, answer }));
  };
  const heldAt = (index: number) => {
    const entry = held[index];
    if (!entry) throw new Error(`upload ${index} was not sent`);
    return entry;
  };
  const accept = (index: number, overrides: Partial<Source> = {}) => {
    const entry = heldAt(index);
    const added = source({ id: `s-${index + 10}`, name: entry.name, ...overrides });
    stored.push(added);
    return act(async () => entry.answer(created(added)));
  };
  const refuse = (index: number, status: number, detail: string) =>
    act(async () => heldAt(index).answer(refusal(status, detail)));
  return { route, held, accept, refuse };
}
