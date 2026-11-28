import { useState, type MouseEvent, type ReactNode } from 'react';

import { navigate } from '@/app/router';
import { Button, type ButtonVariant } from '@/ui/Button';

import type { DocumentSaving } from './useDocumentSaving';

interface LeavingLinkProps {
  to: string;
  variant: ButtonVariant;
  saving: DocumentSaving;
  children: ReactNode;
}

/** Text that may still be on its way to the server, and is given a few seconds to arrive before another screen shows the stored article. */
const isUnsent = (status: DocumentSaving['status']) => status === 'unsaved' || status === 'saving' || status === 'offline';

/** A link out of the editor that first lets the text be saved, for a few seconds at most. */
export function LeavingLink({ to, variant, saving, children }: LeavingLinkProps) {
  const [leaving, setLeaving] = useState(false);

  const leave = (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (!leaving && !isUnsent(saving.status)) return;
    event.preventDefault();
    if (leaving) return;
    setLeaving(true);
    // Whether or not it was saved, the text is also in this browser, and the person asked to leave.
    void saving.saveBeforeLeaving().then(() => navigate(to));
  };

  return (
    <Button href={to} variant={variant} onClick={leave} aria-busy={leaving}>
      {leaving ? 'Saving…' : children}
    </Button>
  );
}
