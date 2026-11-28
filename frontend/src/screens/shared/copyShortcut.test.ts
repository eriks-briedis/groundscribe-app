import { afterEach, describe, expect, it, vi } from 'vitest';

import { copyShortcut } from './copyShortcut';

afterEach(() => vi.unstubAllGlobals());

const on = (navigatorProperties: object) => vi.stubGlobal('navigator', navigatorProperties);

describe('copyShortcut', () => {
  it.each(['MacIntel', 'iPhone', 'iPad', 'iPod touch'])('is ⌘C where the platform is %s', (platform) => {
    on({ platform });

    expect(copyShortcut()).toBe('⌘C');
  });

  it.each(['Win32', 'Linux x86_64', 'Android', ''])('is Ctrl+C where the platform is %j', (platform) => {
    on({ platform });

    expect(copyShortcut()).toBe('Ctrl+C');
  });

  it('prefers the platform the user agent data names', () => {
    on({ platform: 'Linux x86_64', userAgentData: { platform: 'macOS' } });

    expect(copyShortcut()).toBe('⌘C');
  });

  it('is Ctrl+C when the browser says nothing', () => {
    on({});

    expect(copyShortcut()).toBe('Ctrl+C');
  });
});
