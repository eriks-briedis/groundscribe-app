/**
 * A backend, faked at the boundary the app actually talks to.
 *
 * `fetch` is stubbed rather than the client module, so the real client runs:
 * the URL is built, the body serialised, the response parsed. Every request is
 * recorded, because much of what a test asserts is what the app asked for.
 */
import { File as PlatformFile } from 'node:buffer';

import { vi } from 'vitest';

export interface RecordedRequest {
  method: string;
  path: string;
  query: URLSearchParams;
  body: unknown;
}

export interface FakeBackend {
  requests: RecordedRequest[];
  /** Requests that were not plain reads — the evidence a screen acted. */
  commands: RecordedRequest[];
}

/** A file in a multipart body, as far as a test needs to tell which one was sent. */
export interface SentFile {
  name: string;
  type: string;
}

/** The platform's own class: the global one is jsdom's, which `Request` does not know how to encode. */
const PlatformFormData = (
  await new Response('', { headers: { 'content-type': 'application/x-www-form-urlencoded' } }).formData()
).constructor as typeof FormData;

/**
 * A `FormData` that `Request` can encode. Files are kept by name and type, not
 * by content: jsdom's `File` is not one the platform reads either.
 */
class EncodableFormData extends PlatformFormData {
  override append(name: string, value: string | Blob, fileName?: string): void {
    if (typeof value === 'string') {
      super.append(name, value);
      return;
    }
    const named = fileName ?? (value instanceof File ? value.name : 'blob');
    super.append(name, new PlatformFile([named], named, { type: value.type }) as unknown as Blob);
  }
}

/** The JSON a request carried, or for a multipart one its fields, with each file as a {@link SentFile}. */
async function bodyOf(sent: Request | null, init?: RequestInit): Promise<unknown> {
  if (sent?.headers.get('content-type')?.startsWith('multipart/form-data')) {
    const fields: Record<string, string | SentFile> = {};
    // The platform's parser checks for the platform's `File`, not the one jsdom put in its place.
    const jsdomFile = globalThis.File;
    globalThis.File = PlatformFile as unknown as typeof File;
    const parsed = await sent.clone().formData().finally(() => {
      globalThis.File = jsdomFile;
    });
    for (const [name, value] of parsed) {
      fields[name] = typeof value === 'string' ? value : { name: value.name, type: value.type };
    }
    return fields;
  }
  const text = sent ? await sent.clone().text() : undefined;
  const raw = text || (init?.body ? String(init.body) : '');
  return raw ? JSON.parse(raw) : undefined;
}

type Route = unknown | ((request: RecordedRequest) => unknown);

/**
 * Answer `routes` (keyed by path, without the `/api` prefix) and record the rest. A key that ends in `/*` answers
 * every path that begins with what comes before the star, when no route names the path itself.
 * An unrouted path answers 404 naming the URL, so a missing stub fails loudly.
 */
export function fakeBackend(routes: Record<string, Route>): FakeBackend {
  const backend: FakeBackend = { requests: [], commands: [] };

  vi.stubGlobal('FormData', EncodableFormData);
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
      // A caller may pass a `Request` or a URL with an init; unpack both.
      const sent = input instanceof Request ? input : null;
      const url = new URL(sent ? sent.url : String(input), 'http://localhost');
      const path = url.pathname.replace(/^\/api/, '');
      const method = (sent?.method ?? init?.method ?? 'GET').toUpperCase();
      const request: RecordedRequest = {
        method,
        path,
        query: url.searchParams,
        body: await bodyOf(sent, init),
      };
      backend.requests.push(request);
      if (method !== 'GET') backend.commands.push(request);

      const route = routes[path] ?? routes[Object.keys(routes).find((key) => key.endsWith('/*') && path.startsWith(key.slice(0, -1))) ?? ''];
      if (route === undefined) {
        return new Response(JSON.stringify({ detail: `no route for ${path}` }), {
          status: 404,
          headers: { 'content-type': 'application/json' },
        });
      }
      // Awaited, so a route can hold its answer back and a test can look at the screen meanwhile.
      const payload: unknown = await (typeof route === 'function'
        ? (route as (r: RecordedRequest) => unknown)(request)
        : route);
      // A route may answer with a whole `Response` when the status is the point.
      if (payload instanceof Response) return payload;
      return new Response(JSON.stringify(payload), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      });
    }),
  );

  return backend;
}

/** A refusal as the backend words one: a status, a `detail`, and any headers that matter. */
export function refusal(
  status: number,
  detail: unknown,
  headers: Record<string, string> = {},
): Response {
  return new Response(JSON.stringify({ detail }), {
    status,
    headers: { 'content-type': 'application/json', ...headers },
  });
}

/** The refusal for a writer without a model connection: the body names the field, whatever the words. */
export function noConnection(detail = 'Add a model connection in Settings first.'): Response {
  return new Response(JSON.stringify({ detail, field: 'connection' }), { status: 409, headers: { 'content-type': 'application/json' } });
}

/** The answer to a command that has nothing to say back. */
export function noContent(): Response {
  return new Response(null, { status: 204 });
}

/** One frame a fake stream can deliver. */
export interface StreamFrame {
  event: string;
  data: Record<string, unknown>;
}

export interface FakeStream {
  /** Deliver a frame to whoever is listening, as the backend would. */
  emit: (frame: StreamFrame) => void;
  /** Whether the component closed the stream when it went away. */
  closed: () => boolean;
  url: () => string;
}

/**
 * Stand in for `EventSource`, which jsdom does not implement.
 *
 * A class the app constructs, so a test also sees the two usual stream bugs:
 * listening for the wrong event name, and never closing the connection.
 */
export function fakeEventSource(): FakeStream {
  const listeners = new Map<string, Set<EventListener>>();
  const state = { closed: false, url: '' };

  class StubEventSource {
    constructor(url: string) {
      state.url = url;
    }
    addEventListener(name: string, listener: EventListener): void {
      const existing = listeners.get(name) ?? new Set<EventListener>();
      existing.add(listener);
      listeners.set(name, existing);
    }
    removeEventListener(name: string, listener: EventListener): void {
      listeners.get(name)?.delete(listener);
    }
    close(): void {
      state.closed = true;
    }
  }

  vi.stubGlobal('EventSource', StubEventSource);

  return {
    emit: ({ event, data }) => {
      const message = new MessageEvent(event, { data: JSON.stringify(data) });
      for (const listener of listeners.get(event) ?? []) listener(message);
    },
    closed: () => state.closed,
    url: () => state.url,
  };
}
