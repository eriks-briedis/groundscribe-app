import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeBackend, noContent, refusal } from '@/test/backend';
import { API_TYPES, connection, fieldRefusal, testAnswer } from '@/test/connections';

import {
  deleteModelConnection,
  getModelConnection,
  listApiTypes,
  saveModelConnection,
  testModelConnection,
  type ConnectionSettings,
} from './connections';

afterEach(() => vi.unstubAllGlobals());

const SETTINGS: ConnectionSettings = {
  name: 'My model',
  api_type: 'openai_compatible',
  base_url: 'https://api.example.com/v1',
  api_key: 'sk-test-1234',
  keep_api_key: false,
  model: 'example-model',
};

describe('model connections', () => {
  it('lists the API types in the order the server gives them', async () => {
    const backend = fakeBackend({ '/settings/api-types': API_TYPES });

    await expect(listApiTypes()).resolves.toEqual(API_TYPES);
    expect(backend.requests[0]).toMatchObject({ method: 'GET', path: '/settings/api-types' });
  });

  it('reads the stored connection', async () => {
    const stored = connection({ has_api_key: true });
    fakeBackend({ '/settings/model-connection': { connection: stored } });

    await expect(getModelConnection()).resolves.toEqual(stored);
  });

  it('reads no connection as null', async () => {
    fakeBackend({ '/settings/model-connection': { connection: null } });

    await expect(getModelConnection()).resolves.toBeNull();
  });

  it('saves the settings with the test they were tested by', async () => {
    const stored = connection();
    const backend = fakeBackend({ '/settings/model-connection': () => stored });

    await expect(saveModelConnection({ ...SETTINGS, test_id: 'test-1' })).resolves.toEqual(stored);
    expect(backend.commands[0]).toMatchObject({
      method: 'PUT',
      path: '/settings/model-connection',
      body: { ...SETTINGS, test_id: 'test-1' },
    });
  });

  it('puts a refused field beside the sentence about it', async () => {
    fakeBackend({
      '/settings/model-connection': () => fieldRefusal('base_url', 'The base URL must start with http:// or https://.'),
    });

    await expect(saveModelConnection({ ...SETTINGS, base_url: 'x' })).rejects.toMatchObject({
      status: 422,
      field: 'base_url',
      detail: 'The base URL must start with http:// or https://.',
    });
  });

  it('refuses to keep a key that was never stored', async () => {
    fakeBackend({
      '/settings/model-connection': () => refusal(409, 'There is no saved key to keep.'),
    });

    await expect(
      saveModelConnection({ ...SETTINGS, api_key: null, keep_api_key: true }),
    ).rejects.toMatchObject({ status: 409, detail: 'There is no saved key to keep.' });
  });

  it('removes the connection', async () => {
    const backend = fakeBackend({ '/settings/model-connection': () => noContent() });

    await expect(deleteModelConnection()).resolves.toBeUndefined();
    expect(backend.commands[0]).toMatchObject({ method: 'DELETE', path: '/settings/model-connection' });
  });

  it('tests the settings without saving them and returns the report', async () => {
    const answer = testAnswer({ model_ids: ['example-model', 'other-model'] });
    const backend = fakeBackend({ '/settings/model-connection/test': () => answer });

    await expect(testModelConnection(SETTINGS)).resolves.toEqual(answer);
    expect(backend.commands[0]).toMatchObject({
      method: 'POST',
      path: '/settings/model-connection/test',
      body: SETTINGS,
    });
  });

  it('reports a test already running as a conflict', async () => {
    fakeBackend({ '/settings/model-connection/test': () => refusal(409, 'A test is already running.') });

    await expect(testModelConnection(SETTINGS)).rejects.toMatchObject({
      status: 409,
      detail: 'A test is already running.',
    });
  });

  it('carries how long to wait when tests come too often', async () => {
    fakeBackend({
      '/settings/model-connection/test': () =>
        refusal(429, 'Too many tests in a short time. Wait a moment and try again.', { 'Retry-After': '12' }),
    });

    await expect(testModelConnection(SETTINGS)).rejects.toMatchObject({ status: 429, retryAfter: 12 });
  });
});
