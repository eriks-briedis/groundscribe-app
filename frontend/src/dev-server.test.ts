// @vitest-environment node
// Node, not jsdom: importing the Vite config needs Node's own TextEncoder.
/**
 * Which interface the dev server binds. Loopback unless `HOST` says otherwise,
 * and the config itself honours `HOST`, so a bare `npm run dev` behaves the
 * same as any script that wraps it.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';

async function configuredHost(host?: string): Promise<string | boolean | undefined> {
  vi.resetModules();
  if (host === undefined) delete process.env.HOST;
  else process.env.HOST = host;

  const loaded = await import('../vite.config');
  const config = loaded.default as { server?: { host?: string | boolean } };
  return config.server?.host;
}

afterEach(() => {
  delete process.env.HOST;
});

describe('the dev server', () => {
  it('stays on this machine unless it is told otherwise', async () => {
    expect(await configuredHost()).toBe('127.0.0.1');
  });

  it('binds what HOST names, so a wrapper script and a bare `npm run dev` agree', async () => {
    expect(await configuredHost('0.0.0.0')).toBe('0.0.0.0');
  });

  it('accepts a specific interface, not only all or nothing', async () => {
    expect(await configuredHost('192.0.2.10')).toBe('192.0.2.10');
  });

  it('answers only to the host names Vite accepts by default', async () => {
    vi.resetModules();
    const loaded = await import('../vite.config');
    const config = loaded.default as { server?: { allowedHosts?: unknown } };
    expect(config.server?.allowedHosts).toBeUndefined();
  });

  it('accepts the host names listed in ALLOWED_HOSTS', async () => {
    vi.stubEnv('ALLOWED_HOSTS', 'desk.local, desk.example.ts.net');
    vi.resetModules();
    const loaded = await import('../vite.config');
    const config = loaded.default as { server?: { allowedHosts?: unknown } };
    expect(config.server?.allowedHosts).toEqual(['desk.local', 'desk.example.ts.net']);
    vi.unstubAllEnvs();
  });
});
