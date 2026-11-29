/**
 * The one way this application talks to the backend.
 *
 * This file knows how to send a request, how to report a failure and how to
 * follow a stream. It holds no product rules. The typed endpoints in the
 * sibling modules (`auth.ts`, `admin.ts`, `jobs.ts`) are built on `api`, a
 * client typed from `contracts/openapi.json`; `request` remains for bodies the
 * contract cannot type, such as a multipart upload.
 *
 * A guard test keeps `fetch` and `EventSource` out of every other directory.
 */
import createClient, { type Middleware } from 'openapi-fetch';

import type { paths } from '@contracts/api-types';

/**
 * Where the API lives: same origin, under `/api`, which the dev server proxies
 * to the local backend.
 *
 * Absolute rather than relative because a request may be built as a `Request`
 * object, and `new Request('/api/…')` has no base to resolve against outside a
 * document, which is exactly where the tests run.
 */
const API_BASE = `${globalThis.location?.origin ?? 'http://localhost'}/api`;

/** The address of an API path, for what the browser itself fetches, such as a download link. */
export function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}

/** The cookie the backend sets, and the header it expects the value back in. */
export const CSRF_COOKIE = 'groundscribe_csrf';
const CSRF_HEADER = 'X-CSRF-Token';

/**
 * Told when the backend says the session is gone.
 *
 * A module-level listener rather than a parameter on every call: any request can
 * be the one that discovers a lapsed cookie, and threading that through every
 * screen would mean as many places to forget it.
 */
type UnauthorizedListener = () => void;
let unauthorized: UnauthorizedListener = () => undefined;

export function onUnauthorized(listener: UnauthorizedListener): void {
  unauthorized = listener;
}

/** What a failure carries besides its status and message. */
export interface ApiErrorExtra {
  /** Seconds the backend asked the caller to wait (`Retry-After`). */
  retryAfter?: number | null;
  /** The body field a validation error names, when it names one. */
  field?: string | null;
}

/** A request that failed, carrying whatever the backend said about it. */
export class ApiError extends Error {
  readonly retryAfter: number | null;
  readonly field: string | null;

  constructor(
    readonly status: number,
    readonly detail: string,
    extra: ApiErrorExtra = {},
  ) {
    super(detail);
    this.name = 'ApiError';
    this.retryAfter = extra.retryAfter ?? null;
    this.field = extra.field ?? null;
  }
}

/** Said when no answer arrived at all; status 0 marks it. */
export const UNREACHABLE = 'The server could not be reached. Check the connection and try again.';

/** Said for a 503: the backend's own sentence is written for a log, not a person. */
export const BUSY = 'The server is busy and nothing was changed. Try again in a moment.';

/** Said for a 2xx whose body is not JSON, such as a proxy's HTML page in place of the API's answer. */
export const UNREADABLE = 'The server sent an answer this application could not read. Try again in a moment.';

/** Said when a refusal carries no sentence of its own, so that no failure is ever shown as nothing. */
function unexplained(status: number): string {
  return `The server answered ${status}. Try again in a moment.`;
}

type Problem = { detail?: unknown };

function problemDetail(problem: unknown): unknown {
  return (problem as Problem | null | undefined)?.detail;
}

/** FastAPI's `detail` is a string for most errors and a list for validation ones. */
function detailText(problem: unknown, fallback: string): string {
  const detail = problemDetail(problem);
  if (detail === undefined || detail === null || detail === '') return fallback;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    const messages = detail.map((item: unknown) =>
      typeof item === 'object' && item !== null && 'msg' in item
        ? String((item as { msg: unknown }).msg)
        : String(item),
    );
    return messages.join('; ');
  }
  return JSON.stringify(detail);
}

/** The body field the first validation problem points at: `["body", "login"]` is `login`. */
function detailField(problem: unknown): string | null {
  // A refusal the server words itself names its field beside the sentence.
  const named = (problem as { field?: unknown } | null | undefined)?.field;
  if (typeof named === 'string') return named;
  const detail = problemDetail(problem);
  if (!Array.isArray(detail)) return null;
  const first: unknown = detail[0];
  if (typeof first !== 'object' || first === null || !('loc' in first)) return null;
  const loc = (first as { loc: unknown }).loc;
  const last: unknown = Array.isArray(loc) ? loc[loc.length - 1] : null;
  return typeof last === 'string' && last !== 'body' ? last : null;
}

function retryAfterSeconds(response: Response): number | null {
  const header = response.headers.get('Retry-After');
  if (header === null) return null;
  const seconds = Number(header);
  return Number.isFinite(seconds) && seconds >= 0 ? seconds : null;
}

export interface FailureOptions {
  /**
   * False for the calls where 401 does not mean "the session ended": sign-in
   * answers 401 to a wrong password, and signing out of a session that has
   * already gone is no news.
   */
  expectSession?: boolean;
}

function failure(response: Response, problem: unknown, options: FailureOptions): ApiError {
  if (response.status === 401 && options.expectSession !== false) unauthorized();
  // Not `statusText`: HTTP/2 has none, and a bare "Bad Gateway" tells the person nothing to do.
  const detail = response.status === 503 ? BUSY : detailText(problem, unexplained(response.status));
  return new ApiError(response.status, detail, {
    retryAfter: retryAfterSeconds(response),
    field: detailField(problem),
  });
}

/**
 * Turn a typed-client result into either the body or a thrown {@link ApiError}.
 *
 * A response with no content resolves to `undefined`.
 */
export function unwrap<T>(
  result: { data?: T; error?: unknown; response: Response },
  options: FailureOptions = {},
): T {
  if (result.response.ok) return result.data as T;
  throw failure(result.response, result.error, options);
}

/** The CSRF token the backend handed this browser, if it has handed one over. */
export function csrfToken(): string | null {
  const cookies = globalThis.document?.cookie ?? '';
  for (const part of cookies.split(';')) {
    const separator = part.indexOf('=');
    if (separator < 0) continue;
    if (part.slice(0, separator).trim() !== CSRF_COOKIE) continue;
    const value = part.slice(separator + 1).trim();
    try {
      return decodeURIComponent(value);
    } catch {
      return value;
    }
  }
  return null;
}

export type HttpMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

const SAFE_METHODS: readonly string[] = ['GET', 'HEAD', 'OPTIONS'];

/**
 * The headers every request to the API carries, through the typed client or
 * `request`: a state-changing request sends the CSRF token back in a header,
 * which a cross-site form cannot do.
 */
function requestHeaders(method: string, hasJsonBody: boolean): Record<string, string> {
  const headers: Record<string, string> = { accept: 'application/json' };
  if (hasJsonBody) headers['content-type'] = 'application/json';
  if (!SAFE_METHODS.includes(method.toUpperCase())) {
    const token = csrfToken();
    if (token) headers[CSRF_HEADER] = token;
  }
  return headers;
}

/** The longest a busy backend makes a read wait before its one retry. */
const MAX_RETRY_WAIT_SECONDS = 2;

function wait(seconds: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, seconds * 1000));
}

/**
 * Send a request, once, or twice for a read the backend was too busy to answer.
 *
 * Only a GET is repeated: it changes nothing, so asking again is safe. Anything
 * else comes back as the 503 it was and the person decides whether to retry.
 * `fetch` is looked up at call time so a test can replace it.
 */
async function transport(request: Request): Promise<Response> {
  const retryable = request.method === 'GET';
  try {
    const first = await fetch(retryable ? request.clone() : request);
    if (!retryable || first.status !== 503) return first;
    await wait(Math.min(retryAfterSeconds(first) ?? 1, MAX_RETRY_WAIT_SECONDS));
    return await fetch(request);
  } catch {
    throw new ApiError(0, UNREACHABLE);
  }
}

const csrf: Middleware = {
  onRequest({ request }) {
    for (const [name, value] of Object.entries(requestHeaders(request.method, false))) {
      request.headers.set(name, value);
    }
    return request;
  },
};

function parseJson(text: string, response: Response): unknown {
  try {
    return JSON.parse(text);
  } catch {
    throw new ApiError(response.status, UNREADABLE);
  }
}

/** Refuses an unreadable success before the typed client tries to parse it. */
const readable: Middleware = {
  async onResponse({ response }) {
    if (!response.ok || response.status === 204) return undefined;
    const text = await response.clone().text();
    if (text !== '') parseJson(text, response);
    return undefined;
  },
};

/** The client typed from the contract. Endpoint modules call it and `unwrap` the result. */
export const api = createClient<paths>({
  baseUrl: API_BASE,
  credentials: 'same-origin',
  fetch: transport,
});
api.use(csrf, readable);

/**
 * Send one request and return its JSON body.
 *
 * `path` is relative to the API root (`/projects`, not `/api/projects`). A
 * `FormData` body is sent as it is, so the browser can set the multipart
 * boundary; anything else is serialised as JSON. A response with no content
 * resolves to `undefined`.
 */
export async function request<T = unknown>(
  method: HttpMethod,
  path: string,
  body?: unknown,
): Promise<T> {
  const isForm = typeof FormData !== 'undefined' && body instanceof FormData;
  const hasJsonBody = body !== undefined && !isForm;
  const init: RequestInit = {
    method,
    credentials: 'same-origin',
    headers: requestHeaders(method, hasJsonBody),
  };
  if (isForm) init.body = body;
  else if (hasJsonBody) init.body = JSON.stringify(body);

  const response = await transport(new Request(`${API_BASE}${path}`, init));

  if (!response.ok) {
    const problem: unknown = await response.json().catch(() => null);
    throw failure(response, problem, {});
  }
  if (response.status === 204) return undefined as T;
  const text = await response.text();
  if (!text) return undefined as T;
  return parseJson(text, response) as T;
}

/** One frame of a `text/event-stream`, as the backend named it. */
export interface SseFrame {
  event: string;
  data: Record<string, unknown>;
}

/**
 * Purpose: the frame parser for a job's progress stream when it is read through `fetch`, kept for the progress features that follow.
 *
 * Split whole `text/event-stream` frames out of a buffer.
 *
 * Returns what it could parse and what is left over, because a chunk boundary
 * falls wherever the network put it: usually mid-frame, and once mid-word.
 */
export function parseFrames(buffer: string): { frames: SseFrame[]; rest: string } {
  const frames: SseFrame[] = [];
  const parts = buffer.split('\n\n');
  const rest = parts.pop() ?? '';
  for (const part of parts) {
    let event = '';
    let payload = '';
    for (const line of part.split('\n')) {
      if (line.startsWith('event: ')) event = line.slice(7);
      else if (line.startsWith('data: ')) payload = line.slice(6);
    }
    if (!event) continue;
    try {
      frames.push({ event, data: JSON.parse(payload || '{}') as Record<string, unknown> });
    } catch {
      // A frame whose payload is not JSON is a frame this client cannot use.
      // Dropped rather than thrown: one malformed frame must not end a stream
      // whose remaining frames are fine.
    }
  }
  return { frames, rest };
}

/** One frame of a job's progress stream. */
export type JobEvent = SseFrame;

/**
 * Purpose: live progress of a background job (a claim check, a draft), for the screens that start one.
 *
 * Watch a job until it finishes.
 *
 * `EventSource` rather than polling, because the backend already streams and
 * resumes from a sequence number, so a reconnect continues rather than
 * replaying. Returns the unsubscribe the caller must run on unmount.
 */
export function subscribeToJob(jobId: string, onEvent: (event: JobEvent) => void): () => void {
  // Every browser has `EventSource`; jsdom does not, and neither does a
  // server-side render. Progress is an enhancement, so its absence must not
  // take the screen down.
  if (typeof EventSource === 'undefined') return () => undefined;

  const source = new EventSource(`${API_BASE}/jobs/${encodeURIComponent(jobId)}/events`);
  const handle = (event: MessageEvent<string>) => {
    let data: Record<string, unknown> = {};
    try {
      data = JSON.parse(event.data) as Record<string, unknown>;
    } catch {
      data = { raw: event.data };
    }
    onEvent({ event: event.type, data });
  };

  // The backend names its frames (`event: job.status`), and an EventSource only
  // delivers named frames to a listener of that name; `onmessage` would see
  // none of them.
  for (const name of ['job.status', 'job.progress', 'source.extracted', 'claims.progress', 'claims.checked', 'draft.delta', 'draft.done', 'edits.progress', 'edits.proposed', 'edits.done', 'revision.delta', 'revision.done', 'message']) {
    source.addEventListener(name, handle as EventListener);
  }
  return () => source.close();
}
