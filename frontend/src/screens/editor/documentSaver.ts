/**
 * Keeps the server's copy of one article up to date.
 *
 * A plain class rather than state spread over hooks, because the rules are
 * about sequence: one request at a time, the newest text always last, an etag
 * handed from each answer to the next request. React only reads the status.
 */
import { ApiError } from '@/api/client';
import { saveDocument, type SaveOutcome, type StoredDocument } from '@/api/projects';

export type SaveStatus = 'saved' | 'unsaved' | 'saving' | 'offline' | 'conflict' | 'invalid';

/** Quiet time after the last keystroke before an autosave. */
export const AUTOSAVE_DELAY_MS = 1500;

/** Waits between retries after the server could not be reached; the last one repeats. */
export const RETRY_DELAYS_MS: readonly number[] = [2000, 5000, 10_000, 30_000];

export interface SavedCopy {
  document: StoredDocument;
  etag: string;
  /** The ordinal of the revision this copy is. */
  revision: number;
}

export interface SavingView {
  status: SaveStatus;
  revision: number;
  /** The server's reason, while the status is `invalid`. */
  problem: string | null;
  /** The ordinal of the revision saved elsewhere, while the status is `conflict`. */
  conflictRevision: number | null;
  /** The text of the newest save the server accepted since the article was opened; `null` before the first. */
  savedDocument: StoredDocument | null;
}

export type SendDocument = (...args: Parameters<typeof saveDocument>) => Promise<SaveOutcome>;

type Timer = ReturnType<typeof setTimeout>;

/** No answer, or a server that is down or busy: the text is kept and the save is tried again. */
function isUnreachable(failure: unknown): boolean {
  return failure instanceof ApiError && (failure.status === 0 || failure.status >= 500);
}

export class DocumentSaver {
  private view: SavingView;
  private readonly listeners = new Set<() => void>();

  private document: StoredDocument;
  private etag: string;
  /** The newest text has not reached the server. */
  private dirty = false;
  private checkpoint = false;
  private force = false;
  private inFlight = false;
  /** A conflict stops saving until the person chooses what happens to their text. */
  private stopped = false;
  private conflictEtag: string | null = null;
  private failures = 0;
  private debounce: Timer | null = null;
  private retry: Timer | null = null;
  /** False once the screen is gone: whatever is still in flight finishes, but nothing is scheduled. */
  private attached = false;

  constructor(
    private readonly projectId: string,
    initial: SavedCopy,
    private readonly send: SendDocument = saveDocument,
  ) {
    this.document = initial.document;
    this.etag = initial.etag;
    this.view = { status: 'saved', revision: initial.revision, problem: null, conflictRevision: null, savedDocument: null };
  }

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  snapshot = (): SavingView => this.view;

  /** Starts listening for the browser coming back online and for the tab being closed. */
  attach = (): (() => void) => {
    this.attached = true;
    window.addEventListener('online', this.retryNow);
    window.addEventListener('beforeunload', this.confirmLeaving);
    return () => {
      window.removeEventListener('online', this.retryNow);
      window.removeEventListener('beforeunload', this.confirmLeaving);
      this.flush();
      this.clearTimers();
      this.attached = false;
    };
  };

  /** The editor's newest text. */
  change = (document: StoredDocument): void => {
    this.document = document;
    this.dirty = true;
    if (this.stopped || this.inFlight || this.view.status === 'offline') return;
    this.clearTimers();
    this.setView({ status: 'unsaved', problem: null });
    this.debounce = setTimeout(() => void this.run(), AUTOSAVE_DELAY_MS);
  };

  /** Saves now and leaves a kept version, even when nothing changed since the last save. */
  saveNow = (): void => {
    if (this.stopped) return;
    this.checkpoint = true;
    this.clearTimers();
    void this.run();
  };

  retryNow = (): void => {
    if (this.view.status !== 'offline') return;
    this.clearTimers();
    void this.run();
  };

  /** After a conflict: send this tab's text over what was saved elsewhere. */
  keepMine = (): void => {
    if (!this.stopped || this.conflictEtag === null) return;
    this.stopped = false;
    this.etag = this.conflictEtag;
    this.force = true;
    this.dirty = true;
    void this.run();
  };

  /** After a conflict: the newer copy was loaded into the editor, so there is nothing left to send. */
  adopt = (copy: SavedCopy): void => {
    this.clearTimers();
    this.document = copy.document;
    this.etag = copy.etag;
    this.dirty = false;
    this.checkpoint = false;
    this.force = false;
    this.stopped = false;
    this.conflictEtag = null;
    this.failures = 0;
    this.setView({ status: 'saved', revision: copy.revision, problem: null, conflictRevision: null, savedDocument: null });
  };

  private readonly confirmLeaving = (event: BeforeUnloadEvent): void => {
    if (!this.dirty && !this.inFlight) return;
    event.preventDefault();
    // Older browsers show their own text for a non-empty value and ask for one at all.
    event.returnValue = '';
  };

  /** On leaving the screen: one last save for text that has not been sent, without waiting for it. */
  private flush(): void {
    if (this.stopped || this.view.status === 'invalid') return;
    this.clearTimers();
    void this.run();
  }

  private async run(): Promise<void> {
    if (this.inFlight || this.stopped) return;
    if (!this.dirty && !this.checkpoint) return;
    this.clearTimers();

    const { document, checkpoint, force } = this;
    this.dirty = false;
    this.checkpoint = false;
    this.force = false;
    this.inFlight = true;
    this.setView({ status: 'saving', problem: null, conflictRevision: null });

    let outcome: SaveOutcome;
    try {
      outcome = await this.send(this.projectId, { document, baseEtag: this.etag, checkpoint, force });
    } catch (failure) {
      this.inFlight = false;
      this.dirty = true;
      this.checkpoint ||= checkpoint;
      this.force ||= force;
      this.refused(failure);
      return;
    }
    this.inFlight = false;

    if (outcome.status === 'conflict') {
      this.dirty = true;
      this.stopped = true;
      this.conflictEtag = outcome.currentEtag;
      this.setView({ status: 'conflict', conflictRevision: outcome.currentRevision.ordinal });
      return;
    }

    this.etag = outcome.etag;
    this.failures = 0;
    const revision = outcome.revision.ordinal;
    // Text typed meanwhile goes out next, so an older text is never sent after a newer one.
    if (this.dirty || this.checkpoint) {
      this.setView({ revision, savedDocument: document });
      void this.run();
    } else {
      this.setView({ status: 'saved', revision, problem: null, savedDocument: document });
    }
  }

  private refused(failure: unknown): void {
    if (!isUnreachable(failure)) {
      const problem = failure instanceof ApiError ? failure.detail : String(failure);
      this.setView({ status: 'invalid', problem });
      return;
    }
    const wait = RETRY_DELAYS_MS[Math.min(this.failures, RETRY_DELAYS_MS.length - 1)];
    this.failures += 1;
    this.setView({ status: 'offline', problem: null });
    if (this.attached) this.retry = setTimeout(() => void this.run(), wait);
  }

  private clearTimers(): void {
    if (this.debounce !== null) clearTimeout(this.debounce);
    if (this.retry !== null) clearTimeout(this.retry);
    this.debounce = null;
    this.retry = null;
  }

  private setView(change: Partial<SavingView>): void {
    this.view = { ...this.view, ...change };
    for (const listener of this.listeners) listener();
  }
}
