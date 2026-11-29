import { useCallback, useRef, useState } from 'react';

import { Button } from '@/ui/Button';
import { Icon, type IconName } from '@/ui/Icon';
import { useDismiss } from '@/ui/useDismiss';
import { useWindowWidth } from '@/ui/useWindowWidth';

import type { SaveStatus as Status } from './documentSaver';
import type { DocumentSaving } from './useDocumentSaving';

const TEXT: Record<Exclude<Status, 'saved'>, string> = {
  unsaved: 'Unsaved changes',
  saving: 'Saving…',
  offline: 'Not saved. Retrying…',
  conflict: 'Not saved: changed elsewhere',
  invalid: 'Not saved',
  'signed-out': 'Not saved: you were signed out',
};

const ICON: Record<Status, IconName> = {
  saved: 'check',
  unsaved: 'dot-filled',
  saving: 'recheck',
  offline: 'warning',
  conflict: 'warning',
  invalid: 'warning',
  'signed-out': 'warning',
};

function saveStatusText(status: Status, revision: number): string {
  return status === 'saved' ? `Saved, revision ${revision}` : TEXT[status];
}

interface SaveStatusProps {
  saving: DocumentSaving;
  /** Edits the model proposed that are waiting for a decision. */
  unapplied?: number;
}

/**
 * Where saving stands. A phone has no room for the words, so the header shows an icon that is named by
 * them and shows them on a tap; a problem is never left to the icon, and says itself in words.
 */
export function SaveStatus({ saving, unapplied = 0 }: SaveStatusProps) {
  const compact = useWindowWidth() === 'phone';
  const [asked, setAsked] = useState(false);
  const container = useRef<HTMLSpanElement>(null);
  const closeAsked = useCallback(() => setAsked(false), []);
  useDismiss(container, asked, closeAsked);

  // While the text is being saved or is saved, the browser's copy no longer matters.
  const unprotected = saving.backupFailed && saving.status !== 'saved' && saving.status !== 'saving';
  const text =
    saveStatusText(saving.status, saving.revision) +
    (unapplied > 0 ? ` · ${unapplied} ${unapplied === 1 ? 'proposal' : 'proposals'} not yet applied` : '');
  // Typing goes "unsaved", "saving", "saved" every few seconds. The first two are for the eyes: a screen
  // reader hears where it ended up, and any problem, once.
  const passing = saving.status === 'unsaved' || saving.status === 'saving';
  const problem = !passing && saving.status !== 'saved';
  // The words are in the row under the header while they are asked for or while something is wrong.
  const spoken = asked || problem || unprotected;

  const words = (
    <>
      <span className="save-status" aria-live="polite">
        {passing ? <span aria-hidden="true">{text}</span> : text}
      </span>
      {unprotected ? (
        <span className="save-warning" role="alert">
          This browser cannot keep a safety copy. Do not close the tab until it says Saved.
        </span>
      ) : null}
    </>
  );
  const retry =
    saving.status === 'offline' ? (
      <Button variant="quiet" size={compact ? 'lg' : 'sm'} onClick={saving.retryNow}>
        Retry now
      </Button>
    ) : null;

  if (!compact) {
    return (
      <>
        <span className="save-state">{words}</span>
        {retry}
      </>
    );
  }
  return (
    <span ref={container} className="save-state save-state--compact">
      <button
        type="button"
        className={problem ? 'save-indicator save-indicator--problem' : 'save-indicator'}
        aria-label={text}
        aria-expanded={spoken}
        onClick={() => setAsked((was) => !was)}
      >
        <Icon name={ICON[saving.status]} size={saving.status === 'unsaved' ? 10 : 18} />
      </button>
      <span className={spoken ? 'save-state__words' : 'save-state__words visually-hidden'}>
        {words}
        {retry}
      </span>
    </span>
  );
}
