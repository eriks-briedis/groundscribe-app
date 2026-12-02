import { useState } from 'react';

import { ApiError } from '@/api/client';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';
import { Dialog } from '@/ui/Dialog';

export interface ConfirmDialogProps {
  title: string;
  /** What happens if the person goes ahead. */
  consequence: string;
  confirmLabel: string;
  /** Styles the confirm button as an action that ends or removes something. */
  danger?: boolean;
  /** What the dialog says is still being found out: the confirm button waits. */
  pending?: boolean;
  /** Another way to go ahead, beside the confirmation: it does its own thing and closes the dialog, or is refused the same way. */
  alternative?: { label: string; onChoose: () => Promise<void> };
  /** Does the thing and closes the dialog. If it is refused, the dialog stays open and says why. */
  onConfirm: () => Promise<void>;
  onClose: () => void;
}

/** Asks before an action whose effect on somebody else is immediate. */
export function ConfirmDialog({
  title,
  consequence,
  confirmLabel,
  danger = false,
  pending = false,
  alternative,
  onConfirm,
  onClose,
}: ConfirmDialogProps) {
  const [sending, setSending] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);

  const go = async (action: () => Promise<void>) => {
    setSending(true);
    setRefusal(null);
    try {
      await action();
    } catch (problem) {
      setRefusal(problem instanceof ApiError ? problem.detail : String(problem));
      setSending(false);
    }
  };

  return (
    <Dialog
      open
      onClose={onClose}
      title={title}
      // As the description, so the consequence is announced when the dialog opens.
      description={consequence}
      width={480}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          {alternative ? (
            <Button variant="secondary" aria-disabled={sending || pending} onClick={() => void go(alternative.onChoose)}>
              {alternative.label}
            </Button>
          ) : null}
          <Button
            variant={danger ? 'danger' : 'primary'}
            aria-disabled={sending || pending}
            onClick={() => void go(onConfirm)}
          >
            {confirmLabel}
          </Button>
        </>
      }
    >
      {refusal ? <Banner tone="error">{refusal}</Banner> : null}
    </Dialog>
  );
}
