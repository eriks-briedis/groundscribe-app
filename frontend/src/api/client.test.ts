/**
 * The transport: what a request carries, how a failure surfaces, how a stream
 * is read.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeBackend, fakeEventSource } from '@/test/backend';

import {
  ApiError,
  CSRF_COOKIE,
  csrfToken,
  onUnauthorized,
  parseFrames,
  request,
  subscribeToJob,
  unwrap,
} from './client';

function clearCsrf() {
  document.cookie = `${CSRF_COOKIE}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`;
}

function sentInit(call = 0): RequestInit {
  const mock = vi.mocked(globalThis.fetch);
  return mock.mock.calls[call]?.[1] ?? {};
}

function sentHeaders(call = 0): Record<string, string> {
  return (sentInit(call).headers ?? {}) as Record<string, string>;
}

afterEach(() => {
  clearCsrf();
  onUnauthorized(() => undefined);
  vi.unstubAllGlobals();
});

describe('request', () => {
  it('returns the parsed body of a successful read', async () => {
    const backend = fakeBackend({ '/projects': { items: [1, 2] } });

    const body = await request<{ items: number[] }>('GET', '/projects');

    expect(body).toEqual({ items: [1, 2] });
    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: '/projects' });
    expect(backend.commands).toHaveLength(0);
  });

  it('sends cookies to the same origin only', async () => {
    fakeBackend({ '/projects': {} });

    await request('GET', '/projects');

    expect(sentInit().credentials).toBe('same-origin');
  });

  it('sends the CSRF token on a state-changing request when the cookie is set', async () => {
    document.cookie = `${CSRF_COOKIE}=tok%2F123; path=/`;
    const backend = fakeBackend({ '/projects': { id: 'p1' } });

    await request('POST', '/projects', { title: 'Notes' });

    expect(csrfToken()).toBe('tok/123');
    expect(sentHeaders()['X-CSRF-Token']).toBe('tok/123');
    expect(sentHeaders()['content-type']).toBe('application/json');
    expect(backend.commands[0]?.body).toEqual({ title: 'Notes' });
  });

  it('does not send the CSRF token on a read', async () => {
    document.cookie = `${CSRF_COOKIE}=tok; path=/`;
    fakeBackend({ '/projects': {} });

    await request('GET', '/projects');

    expect(sentHeaders()['X-CSRF-Token']).toBeUndefined();
  });

  it('sends no CSRF header before the backend has set the cookie', async () => {
    fakeBackend({ '/auth/sign-in': {} });

    await request('POST', '/auth/sign-in', { login: 'writer' });

    expect(csrfToken()).toBeNull();
    expect('X-CSRF-Token' in sentHeaders()).toBe(false);
  });

  it('throws what the backend said, with the status', async () => {
    fakeBackend({});

    await expect(request('GET', '/missing')).rejects.toMatchObject({
      name: 'ApiError',
      status: 404,
      detail: 'no route for /missing',
    });
  });

  it('flattens a validation error into one readable line', async () => {
    fakeBackend({
      '/projects': () =>
        new Response(JSON.stringify({ detail: [{ msg: 'Title is required' }, { msg: 'Too long' }] }), {
          status: 422,
        }),
    });

    await expect(request('POST', '/projects', {})).rejects.toMatchObject({
      status: 422,
      detail: 'Title is required; Too long',
    });
  });

  it('tells the listener when the session has gone', async () => {
    const listener = vi.fn();
    onUnauthorized(listener);
    fakeBackend({
      '/projects': () => new Response(JSON.stringify({ detail: 'Not signed in' }), { status: 401 }),
    });

    await expect(request('GET', '/projects')).rejects.toBeInstanceOf(ApiError);
    expect(listener).toHaveBeenCalledTimes(1);
  });

  it('resolves to undefined when there is no content', async () => {
    fakeBackend({ '/auth/sign-out': () => new Response(null, { status: 204 }) });

    await expect(request('POST', '/auth/sign-out')).resolves.toBeUndefined();
  });
});

describe('unwrap', () => {
  it('hands back the data of a successful result', () => {
    expect(unwrap({ data: { ok: true }, response: new Response(null, { status: 200 }) })).toEqual({
      ok: true,
    });
  });

  it('throws an ApiError carrying the detail, and reports a lapsed session', () => {
    const listener = vi.fn();
    onUnauthorized(listener);

    expect(() =>
      unwrap({ error: { detail: 'Session expired' }, response: new Response(null, { status: 401 }) }),
    ).toThrowError(new ApiError(401, 'Session expired'));
    expect(listener).toHaveBeenCalledTimes(1);
  });
});

describe('parseFrames', () => {
  it('returns whole frames and keeps the unfinished tail', () => {
    const parsed = parseFrames(
      'event: job.status\ndata: {"state":"running"}\n\nevent: job.progress\ndata: {"done":1',
    );

    expect(parsed.frames).toEqual([{ event: 'job.status', data: { state: 'running' } }]);
    expect(parsed.rest).toBe('event: job.progress\ndata: {"done":1');
  });

  it('drops a frame whose payload is not JSON without losing the next one', () => {
    const parsed = parseFrames('event: a\ndata: nope\n\nevent: b\ndata: {"n":2}\n\n');

    expect(parsed.frames).toEqual([{ event: 'b', data: { n: 2 } }]);
    expect(parsed.rest).toBe('');
  });
});

describe('subscribeToJob', () => {
  it('listens on the job stream and closes it on unsubscribe', () => {
    const stream = fakeEventSource();
    const events: unknown[] = [];

    const unsubscribe = subscribeToJob('job-1', (event) => events.push(event));
    stream.emit({ event: 'job.status', data: { state: 'succeeded' } });

    expect(stream.url()).toMatch(/\/api\/jobs\/job-1\/events$/);
    expect(events).toEqual([{ event: 'job.status', data: { state: 'succeeded' } }]);

    unsubscribe();
    expect(stream.closed()).toBe(true);
  });

  it('is a no-op where there is no EventSource', () => {
    vi.stubGlobal('EventSource', undefined);

    expect(() => subscribeToJob('job-1', () => undefined)()).not.toThrow();
  });
});
