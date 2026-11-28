/**
 * A backend, faked at the boundary the app actually talks to.
 *
 * `fetch` is stubbed rather than the client module, so the real client runs:
 * the URL is built, the body serialised, the response parsed. Every request is
 * recorded, because much of what a test asserts is what the app asked for.
 */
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

type Route = unknown | ((request: RecordedRequest) => unknown);

/**
 * Answer `routes` (keyed by path, without the `/api` prefix) and record the rest.
 * An unrouted path answers 404 naming the URL, so a missing stub fails loudly.
 */
export function fakeBackend(routes: Record<string, Route>): FakeBackend {
  const backend: FakeBackend = { requests: [], commands: [] };

  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
      // A caller may pass a `Request` or a URL with an init; unpack both.
      const sent = input instanceof Request ? input : null;
      const url = new URL(sent ? sent.url : String(input), 'http://localhost');
      const path = url.pathname.replace(/^\/api/, '');
      const method = (sent?.method ?? init?.method ?? 'GET').toUpperCase();
      const sentBody = sent ? await sent.clone().text() : undefined;
      const rawBody = sentBody || (init?.body ? String(init.body) : '');
      const request: RecordedRequest = {
        method,
        path,
        query: url.searchParams,
        body: rawBody ? JSON.parse(rawBody) : undefined,
      };
      backend.requests.push(request);
      if (method !== 'GET') backend.commands.push(request);

      const route = routes[path];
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

/** A response that arrives in pieces, the way a real answer does. */
export interface FakeSse {
  /** The `Response` a route should hand back. */
  response: () => Response;
  /** Push one frame down the open connection. */
  push: (event: string, data: Record<string, unknown>) => Promise<void>;
  /** End the stream, which is what lets the caller's `await` return. */
  end: () => Promise<void>;
}

/**
 * A `text/event-stream` body the test writes to frame by frame, so it can
 * assert that a partial answer is on screen before the rest has arrived.
 */
export function fakeSse(): FakeSse {
  let controller: ReadableStreamDefaultController<Uint8Array> | null = null;
  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    start(open) {
      controller = open;
    },
  });

  // A tick between writes, so React can render each frame separately.
  const settle = () => new Promise<void>((resolve) => setTimeout(resolve, 0));

  return {
    response: () =>
      new Response(stream, { status: 200, headers: { 'content-type': 'text/event-stream' } }),
    push: async (event, data) => {
      controller?.enqueue(encoder.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`));
      await settle();
    },
    end: async () => {
      controller?.close();
      await settle();
    },
  };
}
