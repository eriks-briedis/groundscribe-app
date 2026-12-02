import { useState, type MouseEvent, type ReactNode } from 'react';

import { Link, navigate, navigateFromHere } from '@/app/router';
import { Button, type ButtonSize, type ButtonVariant } from '@/ui/Button';

import type { DocumentSaving } from './useDocumentSaving';

/** What a link out of the editor needs to know of the article's saving. */
export type LeavingSaving = Pick<DocumentSaving, 'status' | 'saveBeforeLeaving'>;

/** Text that may still be on its way to the server, and is given a few seconds to arrive before another screen shows the stored article. */
const isUnsent = (status: LeavingSaving['status']) => status === 'unsaved' || status === 'saving' || status === 'offline';

/** Goes to another page, after the text that may still be on its way has had its few seconds to be sent. */
export function leaveTo(to: string, saving: LeavingSaving): void {
  if (!isUnsent(saving.status)) {
    navigate(to);
    return;
  }
  const navigateLater = navigateFromHere();
  // Whether or not it was saved, the text is also in this browser, and the person asked to leave.
  void saving.saveBeforeLeaving().then(() => navigateLater(to));
}

/** The click handler of a link out of the editor, and whether it is waiting for the text to be saved. */
function useLeaving(to: string, saving: LeavingSaving) {
  const [leaving, setLeaving] = useState(false);

  const leave = (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (!leaving && !isUnsent(saving.status)) return;
    event.preventDefault();
    if (leaving) return;
    setLeaving(true);
    const navigateLater = navigateFromHere();
    // Whether or not it was saved, the text is also in this browser, and the person asked to leave.
    void saving.saveBeforeLeaving().then(() => navigateLater(to));
  };

  return { leaving, leave };
}

interface LeavingLinkProps {
  to: string;
  variant: ButtonVariant;
  size?: ButtonSize;
  saving: LeavingSaving;
  children: ReactNode;
}

/** A link out of the editor that first lets the text be saved, for a few seconds at most. */
export function LeavingLink({ to, variant, size, saving, children }: LeavingLinkProps) {
  const { leaving, leave } = useLeaving(to, saving);

  return (
    <Button href={to} variant={variant} size={size} onClick={leave} aria-busy={leaving}>
      {leaving ? 'Saving…' : children}
    </Button>
  );
}

interface LeavingTextLinkProps {
  to: string;
  saving: LeavingSaving;
  className?: string;
  children: ReactNode;
}

/** `LeavingLink` as a link inside a sentence or a list. */
export function LeavingTextLink({ to, saving, className, children }: LeavingTextLinkProps) {
  const { leaving, leave } = useLeaving(to, saving);

  return (
    <Link to={to} className={className} onClick={leave} aria-busy={leaving}>
      {leaving ? 'Saving…' : children}
    </Link>
  );
}
