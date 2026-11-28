/**
 * The one-time link an administrator passes on.
 *
 * The token arrives once, in the response that issued it, and is held only in
 * this screen's memory: leaving the page loses it, and the panel says so.
 */
import { useEffect, useRef, useState } from 'react';

import type { IssuedLink } from '@/api/admin';
import { Button } from '@/ui/Button';

import { RelativeTime } from '../shared/RelativeTime';

type CopyState = 'idle' | 'copied' | 'select';

/** The address the person opens: this server, as the administrator reached it. */
export function setupLinkUrl(token: string): string {
  return `${window.location.origin}/setup/${encodeURIComponent(token)}`;
}

function selectContents(element: HTMLElement | null): void {
  if (!element) return;
  const range = document.createRange();
  range.selectNodeContents(element);
  const selection = window.getSelection();
  selection?.removeAllRanges();
  selection?.addRange(range);
}

export function IssuedLinkPanel({ issued }: { issued: IssuedLink }) {
  const url = setupLinkUrl(issued.setup_token);
  // An account that has never signed in is being set up; any other is being reset.
  const kind = issued.user.status === 'pending' ? 'setup' : 'reset';
  const [copy, setCopy] = useState<CopyState>('idle');
  const actions = useRef<HTMLDivElement>(null);
  const shown = useRef<HTMLDivElement>(null);

  // Copying is the next thing the administrator does, so that is where focus goes.
  useEffect(() => {
    setCopy('idle');
    actions.current?.querySelector('button')?.focus();
  }, [issued.setup_token]);

  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(url);
      setCopy('copied');
    } catch {
      // The clipboard is unavailable over plain HTTP; selecting the link leaves one keystroke.
      selectContents(shown.current);
      setCopy('select');
    }
  };

  return (
    <section className="card issued-link" aria-labelledby="issued-link-title">
      <h2 id="issued-link-title">
        One-time {kind} link for {issued.user.display_name}
      </h2>
      <div ref={shown} className="mono issued-link__url">
        {url}
      </div>
      <p className="issued-link__about">
        Single use, expires <RelativeTime at={issued.expires_at} />. They set their own password
        with it. Pass it on yourself: this server sends no email. The link is shown only this
        once; if it is lost, issue a new one.
      </p>
      <div ref={actions} className="issued-link__copy">
        <Button variant="secondary" onClick={() => void copyLink()}>
          Copy link
        </Button>
        <span role="status">
          {copy === 'copied' ? 'Copied.' : null}
          {copy === 'select' ? 'Could not copy. The link is selected: press Ctrl+C.' : null}
        </span>
      </div>
    </section>
  );
}
