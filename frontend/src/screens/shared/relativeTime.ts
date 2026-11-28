/** Times as people say them: "5 minutes ago", "yesterday", "in 3 days". */

const UNITS: readonly (readonly [Intl.RelativeTimeFormatUnit, number])[] = [
  ['year', 365 * 86400],
  ['month', 30 * 86400],
  ['week', 7 * 86400],
  ['day', 86400],
  ['hour', 3600],
  ['minute', 60],
];

/** Under this many seconds either way, a moment is "just now". */
const JUST_NOW_SECONDS = 45;

// English, like every other word on the screen; the viewer's own locale would mix languages.
const relative = new Intl.RelativeTimeFormat('en', { numeric: 'auto' });
const absolute = new Intl.DateTimeFormat('en', { dateStyle: 'medium', timeStyle: 'short' });

/** `iso` relative to `now` (milliseconds since the epoch). */
export function relativeTime(iso: string, now: number): string {
  const seconds = (new Date(iso).getTime() - now) / 1000;
  if (Math.abs(seconds) < JUST_NOW_SECONDS) return 'just now';
  for (const [unit, size] of UNITS) {
    if (Math.abs(seconds) >= size) return relative.format(Math.round(seconds / size), unit);
  }
  return relative.format(Math.round(seconds / 60), 'minute');
}

/** The full date and time, in the viewer's time zone, for a tooltip. */
export function absoluteTime(iso: string): string {
  return absolute.format(new Date(iso));
}
