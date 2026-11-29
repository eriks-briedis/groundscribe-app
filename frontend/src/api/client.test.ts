/**
 * The transport: what a request carries, how a failure surfaces, how a stream
 * is read.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeBackend, fakeEventSource, noContent, refusal } from '@/test/backend';

import { createAccount } from './admin';
import { getAuthStatus, signIn, signOut } from './auth';

import {
  ApiError,
  apiUrl,
  BUSY,
  CSRF_COOKIE,
  UNREACHABLE,
  UNREADABLE,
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

function sent(call = 0): Request {
  const request = vi.mocked(globalThis.fetch).mock.calls[call]?.[0];
  if (!(request instanceof Request)) throw new Error(`no request was sent as call ${call}`);
  return request;
}

afterEach(() => {
  clearCsrf();
  onUnauthorized(() => undefined);
  vi.unstubAllGlobals();
  vi.useRealTimers();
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

    expect(sent().credentials).toBe('same-origin');
  });

  it('sends the CSRF token on a state-changing request when the cookie is set', async () => {
    document.cookie = `${CSRF_COOKIE}=tok%2F123; path=/`;
    const backend = fakeBackend({ '/projects': { id: 'p1' } });

    await request('POST', '/projects', { title: 'Notes' });

    expect(csrfToken()).toBe('tok/123');
    expect(sent().headers.get('X-CSRF-Token')).toBe('tok/123');
    expect(sent().headers.get('content-type')).toBe('application/json');
    expect(backend.commands[0]?.body).toEqual({ title: 'Notes' });
  });

  it('does not send the CSRF token on a read', async () => {
    document.cookie = `${CSRF_COOKIE}=tok; path=/`;
    fakeBackend({ '/projects': {} });

    await request('GET', '/projects');

    expect(sent().headers.has('X-CSRF-Token')).toBe(false);
  });

  it('sends no CSRF header before the backend has set the cookie', async () => {
    fakeBackend({ '/auth/sign-in': {} });

    await request('POST', '/auth/sign-in', { login: 'writer' });

    expect(csrfToken()).toBeNull();
    expect(sent().headers.has('X-CSRF-Token')).toBe(false);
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

  it('never reports a failure with nothing to say: without a usable detail it names the status', async () => {
    // What a proxy answers when the backend is down: HTML, and over HTTP/2 no status text.
    fakeBackend({
      '/projects': () => new Response('<html>Bad gateway</html>', { status: 502, statusText: '' }),
      '/empty': () => new Response(null, { status: 500, statusText: '' }),
      '/blank': () => new Response(JSON.stringify({ detail: '' }), { status: 400, statusText: '' }),
    });

    for (const [path, status] of [['/projects', 502], ['/empty', 500], ['/blank', 400]] as const) {
      const failure = await request('POST', path).catch((problem: unknown) => problem);
      expect(failure).toBeInstanceOf(ApiError);
      expect(failure).toMatchObject({
        status,
        detail: `The server answered ${status}. Try again in a moment.`,
        message: `The server answered ${status}. Try again in a moment.`,
      });
    }
  });

  it('reports a successful answer that is not JSON as an ApiError, not a syntax error', async () => {
    fakeBackend({ '/projects': () => new Response('<!doctype html><title>App</title>', { status: 200 }) });

    const failure = await request('GET', '/projects').catch((problem: unknown) => problem);

    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({ status: 200, detail: UNREADABLE });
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

describe('a busy backend', () => {
  it('is asked once more for a read, after the wait it named', async () => {
    vi.useFakeTimers();
    let calls = 0;
    const backend = fakeBackend({
      '/auth/status': () => {
        calls += 1;
        return calls === 1
          ? refusal(503, 'the database is busy', { 'Retry-After': '1' })
          : { setup_required: false, user: null };
      },
    });

    const status = getAuthStatus();
    await vi.advanceTimersByTimeAsync(1000);

    await expect(status).resolves.toEqual({ setup_required: false, user: null });
    expect(backend.requests).toHaveLength(2);
  });

  it('is reported after the second refusal of a read', async () => {
    vi.useFakeTimers();
    const backend = fakeBackend({
      '/auth/status': () => refusal(503, 'the database is busy', { 'Retry-After': '5' }),
    });

    const status = getAuthStatus().catch((error: unknown) => error);
    await vi.advanceTimersByTimeAsync(2000);

    expect(await status).toMatchObject({ status: 503, detail: BUSY, retryAfter: 5 });
    expect(backend.requests).toHaveLength(2);
  });

  it('is not sent a command twice', async () => {
    const backend = fakeBackend({
      '/admin/users': () => refusal(503, 'the database is busy', { 'Retry-After': '5' }),
    });

    await expect(
      createAccount({ display_name: 'Writer', login: 'writer', role: 'user' }),
    ).rejects.toMatchObject({ status: 503, detail: BUSY });
    expect(backend.commands).toHaveLength(1);
  });
});

describe('the typed endpoints', () => {
  it('send the CSRF token and a JSON body on a command', async () => {
    document.cookie = `${CSRF_COOKIE}=tok; path=/`;
    const backend = fakeBackend({ '/auth/sign-in': { id: 'u1' } });

    await signIn('writer', 'a long passphrase');

    expect(sent().headers.get('X-CSRF-Token')).toBe('tok');
    expect(sent().credentials).toBe('same-origin');
    expect(backend.commands[0]?.body).toEqual({ login: 'writer', password: 'a long passphrase' });
  });

  it('do not report a wrong password as a session that ended', async () => {
    const listener = vi.fn();
    onUnauthorized(listener);
    fakeBackend({ '/auth/sign-in': () => refusal(401, 'The sign-in name or password is not correct.') });

    await expect(signIn('writer', 'wrong')).rejects.toMatchObject({ status: 401 });
    expect(listener).not.toHaveBeenCalled();
  });

  it('carry how long a paused sign-in has to wait', async () => {
    fakeBackend({ '/auth/sign-in': () => refusal(429, 'Too many', { 'Retry-After': '840' }) });

    await expect(signIn('writer', 'wrong')).rejects.toMatchObject({ status: 429, retryAfter: 840 });
  });

  it('name the field a validation error points at', async () => {
    fakeBackend({
      '/admin/users': () =>
        refusal(422, [{ loc: ['body', 'login'], msg: 'String too long', type: 'string_too_long' }]),
    });

    await expect(
      createAccount({ display_name: 'Writer', login: 'writer', role: 'user' }),
    ).rejects.toMatchObject({ status: 422, detail: 'String too long', field: 'login' });
  });

  it('name the field a refusal worded by the server points at', async () => {
    fakeBackend({
      '/admin/users': () =>
        new Response(JSON.stringify({ detail: 'That sign-in name is taken.', field: 'login' }), {
          status: 422,
          headers: { 'content-type': 'application/json' },
        }),
    });

    await expect(
      createAccount({ display_name: 'Writer', login: 'writer', role: 'user' }),
    ).rejects.toMatchObject({ status: 422, detail: 'That sign-in name is taken.', field: 'login' });
  });

  it('resolve a command that answers with no content', async () => {
    fakeBackend({ '/auth/sign-out': () => noContent() });

    await expect(signOut()).resolves.toBeUndefined();
  });

  it('name the status when a refusal has no usable detail', async () => {
    fakeBackend({ '/auth/status': () => new Response('<html>Bad gateway</html>', { status: 502, statusText: '' }) });

    await expect(getAuthStatus()).rejects.toMatchObject({
      status: 502,
      detail: 'The server answered 502. Try again in a moment.',
    });
  });

  it('report a successful answer that is not JSON as an ApiError, not a syntax error', async () => {
    fakeBackend({ '/auth/status': () => new Response('<!doctype html><title>App</title>', { status: 200 }) });

    const failure = await getAuthStatus().catch((problem: unknown) => problem);

    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({ status: 200, detail: UNREADABLE });
  });

  it('say the server could not be reached when no answer arrives', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));

    await expect(getAuthStatus()).rejects.toMatchObject({ status: 0, detail: UNREACHABLE });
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

  it('hears the frame that says a source was read, which the backend names itself', () => {
    const stream = fakeEventSource();
    const events: unknown[] = [];
    subscribeToJob('job-1', (event) => events.push(event));

    stream.emit({ event: 'source.extracted', data: { payload: { status: 'ready' } } });

    expect(events).toEqual([{ event: 'source.extracted', data: { payload: { status: 'ready' } } }]);
  });

  it('hears the frames a check reports, which the backend names itself', () => {
    const stream = fakeEventSource();
    const events: string[] = [];
    subscribeToJob('job-1', (event) => events.push(event.event));

    stream.emit({ event: 'claims.progress', data: { payload: { done: 1, total: 3 } } });
    stream.emit({ event: 'claims.checked', data: { payload: { checked: 3 } } });

    expect(events).toEqual(['claims.progress', 'claims.checked']);
  });

  it('hears the frames a run of proposed edits reports, which the backend names itself', () => {
    const stream = fakeEventSource();
    const events: string[] = [];
    subscribeToJob('job-1', (event) => events.push(event.event));

    stream.emit({ event: 'edits.progress', data: { payload: { done: 1, total: 3 } } });
    stream.emit({ event: 'edits.proposed', data: { payload: { proposal_ids: ['x-1'], comment_ids: ['m-1'] } } });
    stream.emit({ event: 'edits.done', data: { payload: { proposed: 1 } } });

    expect(events).toEqual(['edits.progress', 'edits.proposed', 'edits.done']);
  });

  it('hears the frames a revision of the whole article reports, which the backend names itself', () => {
    const stream = fakeEventSource();
    const events: string[] = [];
    subscribeToJob('job-1', (event) => events.push(event.event));

    stream.emit({ event: 'revision.delta', data: { payload: { text: 'Lead with the failure.' } } });
    stream.emit({ event: 'revision.done', data: { payload: { words: 4, sources_used: 1, sources_cut: false } } });

    expect(events).toEqual(['revision.delta', 'revision.done']);
  });

  it('gives the address of an API path for what the browser itself fetches', () => {
    expect(apiUrl('/projects/p-1/sources')).toMatch(/\/api\/projects\/p-1\/sources$/);
  });

  it('is a no-op where there is no EventSource', () => {
    vi.stubGlobal('EventSource', undefined);

    expect(() => subscribeToJob('job-1', () => undefined)()).not.toThrow();
  });
});
