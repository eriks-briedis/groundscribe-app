/**
 * Keeps the server's copy of one article up to date.
 *
 * A plain class rather than state spread over hooks, because the rules are
 * about sequence: one request at a time, the newest text always last, an etag
 * handed from each answer to the next request. React only reads the status.
 */
import { ApiError } from '@/api/client';
import { openDocument, saveDocument, type OpenedDocument, type SaveOutcome, type StoredDocument } from '@/api/projects';

import { clearBackup, writeBackup } from './localBackup';
import { sameDocument } from './sameDocument';

export type SaveStatus = 'saved' | 'unsaved' | 'saving' | 'offline' | 'conflict' | 'invalid' | 'signed-out';

/** Quiet time after the last keystroke before an autosave. */
export const AUTOSAVE_DELAY_MS = 1500;

/** Quiet time after the last keystroke before the safety copy in this browser is written. */
export const BACKUP_DELAY_MS = 300;

/** The longest a person is kept from leaving for another screen while the text is sent. */
export const LEAVE_WAIT_MS = 3000;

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
  /** The browser refused the safety copy of the text that has not been saved. */
  backupFailed: boolean;
}

type SendDocument = (...args: Parameters<typeof saveDocument>) => Promise<SaveOutcome>;

/** Asks the server for the article as it is now. */
type FetchCurrent = (projectId: string) => Promise<OpenedDocument>;

export interface SaverDependencies {
  send?: SendDocument;
  fetchCurrent?: FetchCurrent;
  /** Text from an earlier visit that was never saved: it starts as unsaved, and the autosave sends it. */
  recovered?: StoredDocument;
}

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
  /** A conflict or an ended session stops saving until the person chooses what happens to their text. */
  private stopped = false;
  private conflictEtag: string | null = null;
  private failures = 0;
  /** Texts sent since the last answer that arrived: a request that got no answer may still have reached the server. */
  private unanswered: StoredDocument[] = [];
  private debounce: Timer | null = null;
  private retry: Timer | null = null;
  private backupTimer: Timer | null = null;
  /** False once the screen is gone: whatever is still in flight finishes, but nothing is scheduled. */
  private attached = false;

  private readonly send: SendDocument;
  private readonly fetchCurrent: FetchCurrent;

  constructor(
    private readonly projectId: string,
    initial: SavedCopy,
    { send = saveDocument, fetchCurrent = openDocument, recovered }: SaverDependencies = {},
  ) {
    this.send = send;
    this.fetchCurrent = fetchCurrent;
    this.document = recovered ?? initial.document;
    this.etag = initial.etag;
    this.dirty = recovered !== undefined;
    this.view = {
      status: this.dirty ? 'unsaved' : 'saved',
      revision: initial.revision,
      problem: null,
      conflictRevision: null,
      savedDocument: null,
      backupFailed: false,
    };
  }

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  snapshot = (): SavingView => this.view;

  /** Starts listening for the browser coming back online and for the tab being closed or hidden. */
  attach = (): (() => void) => {
    this.attached = true;
    window.addEventListener('online', this.retryNow);
    window.addEventListener('beforeunload', this.confirmLeaving);
    window.addEventListener('pagehide', this.keepSafetyCopy);
    document.addEventListener('visibilitychange', this.keepSafetyCopyWhenHidden);
    if (this.dirty) this.debounce = setTimeout(() => void this.run(), AUTOSAVE_DELAY_MS);
    return () => {
      window.removeEventListener('online', this.retryNow);
      window.removeEventListener('beforeunload', this.confirmLeaving);
      window.removeEventListener('pagehide', this.keepSafetyCopy);
      document.removeEventListener('visibilitychange', this.keepSafetyCopyWhenHidden);
      // Whatever happens to the request below, the text is already safe here.
      this.writeBackupNow();
      this.flush();
      this.clearTimers();
      this.attached = false;
    };
  };

  /** The editor's newest text. */
  change = (document: StoredDocument): void => {
    this.document = document;
    this.dirty = true;
    this.scheduleBackup();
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

  /**
   * Before going to another screen: sends what is unsent, and resolves when it
   * is saved, when saving fails, or after `LEAVE_WAIT_MS`, whichever is first.
   */
  saveBeforeLeaving = (): Promise<void> => {
    if (!this.dirty && !this.inFlight && !this.checkpoint) return Promise.resolve();
    return new Promise((resolve) => {
      const finish = () => {
        unsubscribe();
        clearTimeout(timer);
        resolve();
      };
      const timer = setTimeout(finish, LEAVE_WAIT_MS);
      const unsubscribe = this.subscribe(() => {
        if (this.settled()) finish();
      });
      this.flush();
      if (this.settled()) finish();
    });
  };

  /** The text was chosen over a newer article: it is saved on top of it, as a version of its own. */
  recover = (document: StoredDocument): void => {
    this.checkpoint = true;
    this.change(document);
  };

  /** The person threw the safety copy away; a copy of text that is unsaved now is kept all the same. */
  discardBackup = (): void => {
    clearBackup(this.projectId);
    this.writeBackupNow();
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
    this.unanswered = [];
    this.cancelBackup();
    clearBackup(this.projectId);
    this.setView({
      status: 'saved',
      revision: copy.revision,
      problem: null,
      conflictRevision: null,
      savedDocument: null,
      backupFailed: false,
    });
  };

  private readonly confirmLeaving = (event: BeforeUnloadEvent): void => {
    if (!this.dirty && !this.inFlight) return;
    event.preventDefault();
    // Older browsers show their own text for a non-empty value and ask for one at all.
    event.returnValue = '';
  };

  private readonly keepSafetyCopy = (): void => this.writeBackupNow();

  private readonly keepSafetyCopyWhenHidden = (): void => {
    if (document.visibilityState === 'hidden') this.writeBackupNow();
  };

  /** One last save for text that has not been sent, without waiting for it; nothing is sent when saving has stopped. */
  private flush(): void {
    if (this.stopped || this.view.status === 'invalid') return;
    this.clearTimers();
    void this.run();
  }

  /** Nothing more can be done for now: the text is saved, or saving has stopped or failed. */
  private settled(): boolean {
    if (!this.dirty && !this.inFlight && !this.checkpoint) return true;
    return this.stopped || this.view.status === 'offline' || this.view.status === 'invalid';
  }

  private scheduleBackup(): void {
    this.cancelBackup();
    this.backupTimer = setTimeout(() => this.writeBackupNow(), BACKUP_DELAY_MS);
  }

  private cancelBackup(): void {
    if (this.backupTimer !== null) clearTimeout(this.backupTimer);
    this.backupTimer = null;
  }

  /** Puts the newest text that is not saved into this browser's storage, now. */
  private writeBackupNow(): void {
    this.cancelBackup();
    // A request in flight may still never arrive, so its text counts as unsaved.
    if (!this.dirty && !this.inFlight) return;
    const written = writeBackup(this.projectId, { baseEtag: this.etag, document: this.document });
    if (this.view.backupFailed === written) this.setView({ backupFailed: !written });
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
      if (isUnreachable(failure) && this.unanswered.at(-1) !== document) this.unanswered.push(document);
      this.refused(failure);
      return;
    }

    if (outcome.status === 'conflict') {
      // The request stays in flight while the server is asked, so nothing is sent beside it.
      const stored = await this.alreadyStored(document);
      this.inFlight = false;
      if (stored === null) {
        this.dirty = true;
        this.stopped = true;
        this.conflictEtag = outcome.currentEtag;
        this.writeBackupNow();
        this.setView({ status: 'conflict', conflictRevision: outcome.currentRevision.ordinal });
        return;
      }
      this.checkpoint ||= checkpoint;
      // The text typed since, or the one that was sent now, may be newer than what the server holds.
      this.dirty ||= !sameDocument(stored.document, this.document);
      this.accepted(stored.etag, stored.revision.ordinal, stored.document);
      return;
    }

    this.inFlight = false;
    this.accepted(outcome.etag, outcome.revision.ordinal, document);
  }

  /**
   * After a refusal as a conflict: the article as the server holds it, when
   * that is a text this saver sent. Then an earlier save did arrive and only
   * its answer was lost, so nobody else changed anything. `null` for a real
   * conflict, or when the server cannot be asked.
   */
  private async alreadyStored(sent: StoredDocument): Promise<OpenedDocument | null> {
    let current: OpenedDocument;
    try {
      current = await this.fetchCurrent(this.projectId);
    } catch {
      return null;
    }
    const ours = [...this.unanswered, sent];
    return ours.some((candidate) => sameDocument(candidate, current.document)) ? current : null;
  }

  /** The server holds `saved` at this etag. */
  private accepted(etag: string, revision: number, saved: StoredDocument): void {
    this.etag = etag;
    this.failures = 0;
    this.unanswered = [];
    // Text typed meanwhile goes out next, so an older text is never sent after a newer one.
    if (this.dirty || this.checkpoint) {
      this.setView({ revision, savedDocument: saved });
      void this.run();
      return;
    }
    this.cancelBackup();
    clearBackup(this.projectId);
    this.setView({ status: 'saved', revision, problem: null, savedDocument: saved, backupFailed: false });
  }

  private refused(failure: unknown): void {
    this.writeBackupNow();
    if (failure instanceof ApiError && failure.status === 401) {
      // The text stays here for when the person signs in again; trying would only be refused again.
      this.stopped = true;
      this.setView({ status: 'signed-out', problem: null });
      return;
    }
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
