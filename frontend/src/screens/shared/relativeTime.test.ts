import { describe, expect, it } from 'vitest';

import { absoluteTime, relativeTime } from './relativeTime';

const NOW = Date.parse('2026-03-10T12:00:00Z');
const at = (iso: string) => relativeTime(iso, NOW);

describe('relativeTime', () => {
  it('calls the last few seconds "just now"', () => {
    expect(at('2026-03-10T11:59:40Z')).toBe('just now');
  });

  it('counts in the largest unit that fits', () => {
    expect(at('2026-03-10T11:55:00Z')).toBe('5 minutes ago');
    expect(at('2026-03-10T09:00:00Z')).toBe('3 hours ago');
    expect(at('2026-03-09T12:00:00Z')).toBe('yesterday');
    expect(at('2026-03-03T12:00:00Z')).toBe('last week');
    expect(at('2026-01-05T12:00:00Z')).toBe('2 months ago');
  });

  it('looks forward as well as back, for an expiry', () => {
    expect(at('2026-03-13T11:59:59Z')).toBe('in 3 days');
    expect(at('2026-03-10T13:00:00Z')).toBe('in 1 hour');
  });
});

describe('absoluteTime', () => {
  it('gives the date and the time of day', () => {
    expect(absoluteTime('2026-03-10T12:00:00Z')).toMatch(/Mar 10, 2026.*\d{1,2}:\d{2}/);
  });
});
