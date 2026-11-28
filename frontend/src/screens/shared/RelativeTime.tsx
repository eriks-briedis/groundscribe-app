import { absoluteTime, relativeTime } from './relativeTime';

/** A moment in plain words, with the exact time one hover away. */
export function RelativeTime({ at }: { at: string }) {
  return (
    <time dateTime={at} title={absoluteTime(at)}>
      {relativeTime(at, Date.now())}
    </time>
  );
}
