import { useCallback, useState } from 'react';

/** A decision about text the article has already changed. `problem` is why it could not be sent, or `null` while it is on its way. */
export interface Held<Kind extends string> {
  decision: Kind;
  problem: string | null;
}

export interface HeldDecisions<Kind extends string> {
  held: ReadonlyMap<string, Held<Kind>>;
  hold: (changes: ReadonlyMap<string, Held<Kind>>) => void;
  release: (ids: readonly string[]) => void;
}

/**
 * The decisions the article is ahead of the server on, by what they are about.
 *
 * The article changes first and the server is told afterwards, and never the other way round: the writer
 * keeps typing while the server is told, so text is not changed back when the telling fails. The decision
 * waits here, with the reason, for another try.
 */
export function useHeldDecisions<Kind extends string>(): HeldDecisions<Kind> {
  const [held, setHeld] = useState<ReadonlyMap<string, Held<Kind>>>(new Map());
  const hold = useCallback((changes: ReadonlyMap<string, Held<Kind>>) => setHeld((current) => new Map([...current, ...changes])), []);
  const release = useCallback((ids: readonly string[]) => setHeld((current) => new Map([...current].filter(([id]) => !ids.includes(id)))), []);
  return { held, hold, release };
}
