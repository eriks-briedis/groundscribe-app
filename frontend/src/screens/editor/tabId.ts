/**
 * Which browser tab this is, so that two tabs never share one safety copy.
 *
 * The id lives in `sessionStorage`, which a reload keeps and a new tab starts
 * empty. A duplicated tab copies it, though, so a tab that opens the editor
 * asks the others whether anybody already has its id.
 */
const TAB_CHANNEL = 'groundscribe:tabs';

const STORAGE_KEY = 'groundscribe:tab';

/** Where the id is kept when the session cannot hold it, or after it was changed and the session refused. */
let memory: string | null = null;

/** Random, and not from `randomUUID`, which a page served over plain HTTP does not have. */
export function randomId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(8));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
}

export function currentTabId(): string {
  if (memory !== null) return memory;
  try {
    const stored = sessionStorage.getItem(STORAGE_KEY);
    if (stored !== null) return stored;
    const created = randomId();
    sessionStorage.setItem(STORAGE_KEY, created);
    return created;
  } catch {
    memory = randomId();
    return memory;
  }
}

function renewTabId(): void {
  const next = randomId();
  try {
    sessionStorage.setItem(STORAGE_KEY, next);
  } catch {
    // The id still changes for as long as this page lives.
    memory = next;
  }
}

type TabMessage = { kind: 'announce'; id: string; from: string } | { kind: 'taken'; id: string; to: string };

function asMessage(data: unknown): TabMessage | null {
  if (typeof data !== 'object' || data === null) return null;
  const message = data as Record<string, unknown>;
  if (typeof message.id !== 'string') return null;
  if (message.kind === 'announce' && typeof message.from === 'string') return { kind: 'announce', id: message.id, from: message.from };
  if (message.kind === 'taken' && typeof message.to === 'string') return { kind: 'taken', id: message.id, to: message.to };
  return null;
}

/**
 * Says which id this tab has and answers tabs that announce the same one; a
 * live tab that already has it answers this tab, which then takes a new id.
 * Without `BroadcastChannel` nothing is checked. Returns the way to stop.
 */
export function watchTabId(): () => void {
  if (typeof BroadcastChannel === 'undefined') return () => undefined;
  const channel = new BroadcastChannel(TAB_CHANNEL);
  // Tells this announcement from the answers to another tab's.
  const self = randomId();
  channel.onmessage = (event: MessageEvent<unknown>) => {
    const message = asMessage(event.data);
    if (message === null || message.id !== currentTabId()) return;
    if (message.kind === 'announce') channel.postMessage({ kind: 'taken', id: message.id, to: message.from });
    else if (message.to === self) renewTabId();
  };
  channel.postMessage({ kind: 'announce', id: currentTabId(), from: self });
  return () => channel.close();
}
