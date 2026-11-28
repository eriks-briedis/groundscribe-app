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
  onConfirm,
  onClose,
}: ConfirmDialogProps) {
  const [sending, setSending] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);

  const confirm = async () => {
    setSending(true);
    setRefusal(null);
    try {
      await onConfirm();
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
          <Button
            variant={danger ? 'danger' : 'primary'}
            aria-disabled={sending}
            onClick={() => void confirm()}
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
