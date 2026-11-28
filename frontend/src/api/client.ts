/**
 * The one way this application talks to the backend.
 *
 * This file knows how to send a request, how to report a failure and how to
 * follow a stream. It holds no product rules. Typed endpoints generated from
 * `contracts/openapi.json` join it once the contract exists; until then
 * `request` is a small typed helper over plain `fetch`.
 *
 * A guard test keeps `fetch` and `EventSource` out of every other directory.
 */

/**
 * Where the API lives: same origin, under `/api`, which the dev server proxies
 * to the local backend.
 *
 * Absolute rather than relative because a request may be built as a `Request`
 * object, and `new Request('/api/…')` has no base to resolve against outside a
 * document, which is exactly where the tests run.
 */
export const API_BASE = `${globalThis.location?.origin ?? 'http://localhost'}/api`;

/** The cookie the backend sets, and the header it expects the value back in. */
export const CSRF_COOKIE = 'groundscribe_csrf';
export const CSRF_HEADER = 'X-CSRF-Token';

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

/** A request that failed, carrying whatever the backend said about it. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly detail: string,
  ) {
    super(detail || `request failed with ${status}`);
    this.name = 'ApiError';
  }
}

type Problem = { detail?: unknown };

/** FastAPI's `detail` is a string for most errors and a list for validation ones. */
function detailText(problem: unknown, fallback: string): string {
  const detail = (problem as Problem | null | undefined)?.detail;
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

/**
 * Turn a generated-client result into either the body or a thrown {@link ApiError}.
 *
 * The shape is what `openapi-fetch` returns, so the typed endpoints can use it
 * unchanged.
 */
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (result.data !== undefined) return result.data;
  if (result.response.status === 401) unauthorized();
  throw new ApiError(
    result.response.status,
    detailText(result.error, result.response.statusText),
  );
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
 * The headers every request to the API carries.
 *
 * Exported so the typed client can share them: a state-changing request sends
 * the CSRF token back in a header, which a cross-site form cannot do.
 */
export function requestHeaders(method: string, hasJsonBody: boolean): Record<string, string> {
  const headers: Record<string, string> = { accept: 'application/json' };
  if (hasJsonBody) headers['content-type'] = 'application/json';
  if (!SAFE_METHODS.includes(method.toUpperCase())) {
    const token = csrfToken();
    if (token) headers[CSRF_HEADER] = token;
  }
  return headers;
}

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

  const response = await fetch(`${API_BASE}${path}`, init);

  if (!response.ok) {
    if (response.status === 401) unauthorized();
    const problem: unknown = await response.json().catch(() => null);
    throw new ApiError(response.status, detailText(problem, response.statusText));
  }
  if (response.status === 204) return undefined as T;
  const text = await response.text();
  if (!text) return undefined as T;
  return JSON.parse(text) as T;
}

/** One frame of a `text/event-stream`, as the backend named it. */
export interface SseFrame {
  event: string;
  data: Record<string, unknown>;
}

/**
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
  for (const name of ['job.status', 'job.progress', 'message']) {
    source.addEventListener(name, handle as EventListener);
  }
  return () => source.close();
}
