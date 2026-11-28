/**
 * How the tabs of one browser tell each other that somebody signed in or out.
 *
 * The session cookie is shared by every tab, so signing out in one ends the
 * session of all of them; without a word from that tab the others would keep
 * showing protected content until their next request. The signal says only
 * what happened, never who: a tab that hears "signed-in" asks the server.
 *
 * `BroadcastChannel` where the browser has it; otherwise a key in
 * `localStorage`, whose `storage` event reaches every other tab.
 */
export type SessionSignal = 'signed-in' | 'signed-out';

/** The channel name, and the storage key of the fallback. */
export const SESSION_CHANNEL = 'groundscribe:session';

export interface SessionLine {
  /** Tell the other tabs. This tab does not hear its own signal. */
  announce: (signal: SessionSignal) => void;
  close: () => void;
}

function asSignal(value: unknown): SessionSignal | null {
  return value === 'signed-in' || value === 'signed-out' ? value : null;
}

function broadcastLine(onSignal: (signal: SessionSignal) => void): SessionLine {
  const channel = new BroadcastChannel(SESSION_CHANNEL);
  channel.onmessage = (event: MessageEvent<unknown>) => {
    const signal = asSignal(event.data);
    if (signal) onSignal(signal);
  };
  return { announce: (signal) => channel.postMessage(signal), close: () => channel.close() };
}

function storageLine(onSignal: (signal: SessionSignal) => void): SessionLine {
  const onStorage = (event: StorageEvent) => {
    if (event.key !== SESSION_CHANNEL) return;
    const signal = asSignal(event.newValue?.split(' ')[0]);
    if (signal) onSignal(signal);
  };
  window.addEventListener('storage', onStorage);
  return {
    announce: (signal) => {
      try {
        // The time makes each value new: storage events fire only when the value changes.
        localStorage.setItem(SESSION_CHANNEL, `${signal} ${Date.now()}`);
      } catch {
        // Storage can be switched off; the other tabs then find out on their next request.
      }
    },
    close: () => window.removeEventListener('storage', onStorage),
  };
}

export function openSessionLine(onSignal: (signal: SessionSignal) => void): SessionLine {
  return typeof BroadcastChannel === 'undefined' ? storageLine(onSignal) : broadcastLine(onSignal);
}
