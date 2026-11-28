import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { currentTabId, randomId, watchTabId } from './tabId';

const STORAGE_KEY = 'groundscribe:tab';
const TAB_CHANNEL = 'groundscribe:tabs';

/** Delivers to the other channels of the same name at once, as the browser does a moment later. */
class FakeBroadcastChannel {
  static open: FakeBroadcastChannel[] = [];
  onmessage: ((event: MessageEvent<unknown>) => void) | null = null;

  constructor(readonly name: string) {
    FakeBroadcastChannel.open.push(this);
  }

  postMessage(data: unknown): void {
    for (const other of FakeBroadcastChannel.open) {
      if (other !== this && other.name === this.name) other.onmessage?.({ data } as MessageEvent<unknown>);
    }
  }

  close(): void {
    FakeBroadcastChannel.open = FakeBroadcastChannel.open.filter((channel) => channel !== this);
  }
}

beforeEach(() => {
  sessionStorage.clear();
  FakeBroadcastChannel.open = [];
  vi.stubGlobal('BroadcastChannel', FakeBroadcastChannel);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('the id of this tab', () => {
  it('is made on first use, kept in the session, and the same ever after', () => {
    const id = currentTabId();

    expect(id).toMatch(/^[0-9a-f]{16}$/);
    expect(sessionStorage.getItem(STORAGE_KEY)).toBe(id);
    expect(currentTabId()).toBe(id);
  });

  it('is the one the session already holds, as after a reload', () => {
    sessionStorage.setItem(STORAGE_KEY, 'tab-kept');

    expect(currentTabId()).toBe('tab-kept');
  });

  it('is different each time one is made', () => {
    expect(randomId()).not.toBe(randomId());
  });

  it('is kept in memory, and stays the same, when the session cannot hold it', async () => {
    vi.resetModules();
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError');
    });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError');
    });
    const fresh = await import('./tabId');

    const id = fresh.currentTabId();

    expect(id).toMatch(/^[0-9a-f]{16}$/);
    expect(fresh.currentTabId()).toBe(id);
  });
});

describe('finding out that a tab was duplicated', () => {
  /** Another tab, reduced to what it hears and says. */
  function otherTab() {
    const channel = new FakeBroadcastChannel(TAB_CHANNEL);
    const heard: unknown[] = [];
    channel.onmessage = (event) => heard.push(event.data);
    return { channel, heard };
  }

  it('announces its id on the tabs channel', () => {
    sessionStorage.setItem(STORAGE_KEY, 'tab-x');
    const other = otherTab();

    watchTabId();

    expect(other.heard).toEqual([{ kind: 'announce', id: 'tab-x', from: expect.any(String) }]);
  });

  it('takes a new id when a live tab answers that it has the same one', () => {
    sessionStorage.setItem(STORAGE_KEY, 'tab-x');
    const other = otherTab();
    watchTabId();
    const announced = other.heard[0] as { from: string };

    other.channel.postMessage({ kind: 'taken', id: 'tab-x', to: announced.from });

    expect(currentTabId()).not.toBe('tab-x');
    expect(sessionStorage.getItem(STORAGE_KEY)).toBe(currentTabId());
  });

  it('answers a tab that announces the id this one has, and keeps its own id', () => {
    sessionStorage.setItem(STORAGE_KEY, 'tab-x');
    const other = otherTab();
    watchTabId();
    other.heard.length = 0;

    other.channel.postMessage({ kind: 'announce', id: 'tab-x', from: 'newcomer' });

    expect(other.heard).toEqual([{ kind: 'taken', id: 'tab-x', to: 'newcomer' }]);
    expect(currentTabId()).toBe('tab-x');
  });

  it('says nothing, and changes nothing, for an announcement of another id', () => {
    sessionStorage.setItem(STORAGE_KEY, 'tab-x');
    const other = otherTab();
    watchTabId();
    other.heard.length = 0;

    other.channel.postMessage({ kind: 'announce', id: 'tab-y', from: 'newcomer' });

    expect(other.heard).toEqual([]);
    expect(currentTabId()).toBe('tab-x');
  });

  it('ignores an answer meant for another tab', () => {
    sessionStorage.setItem(STORAGE_KEY, 'tab-x');
    const other = otherTab();
    watchTabId();

    other.channel.postMessage({ kind: 'taken', id: 'tab-x', to: 'somebody else' });

    expect(currentTabId()).toBe('tab-x');
  });

  it.each([['text'], [null], [{ kind: 'other', id: 'tab-x' }], [{ kind: 'taken' }]])('ignores %j', (message) => {
    sessionStorage.setItem(STORAGE_KEY, 'tab-x');
    const other = otherTab();
    watchTabId();
    other.heard.length = 0;

    other.channel.postMessage(message);

    expect(other.heard).toEqual([]);
    expect(currentTabId()).toBe('tab-x');
  });

  it('stops listening when told to', () => {
    sessionStorage.setItem(STORAGE_KEY, 'tab-x');
    const other = otherTab();
    const stop = watchTabId();
    other.heard.length = 0;

    stop();
    other.channel.postMessage({ kind: 'announce', id: 'tab-x', from: 'newcomer' });

    expect(other.heard).toEqual([]);
  });

  it('does nothing where there is no BroadcastChannel', () => {
    vi.stubGlobal('BroadcastChannel', undefined);

    expect(() => watchTabId()()).not.toThrow();
  });
});
