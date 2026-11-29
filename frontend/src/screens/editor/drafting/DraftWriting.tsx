import { useEffect, useRef } from 'react';

import { Button } from '@/ui/Button';
import { Spinner } from '@/ui/Spinner';

import type { ProjectDraft } from './useDraft';

/** The text that has arrived so far, read-only, scrolled to its end as more comes. */
function Preview({ text }: { text: string }) {
  const box = useRef<HTMLPreElement>(null);
  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [text]);
  return (
    // Focusable, so that the keyboard can scroll it.
    <pre ref={box} className="draft-writing__text" tabIndex={0} aria-label="The draft so far">
      {text}
    </pre>
  );
}

/** The draft while it is written: how far it is, a way to stop it, and the text as it arrives. */
export function DraftWriting({ draft }: { draft: ProjectDraft }) {
  return (
    <section className="draft-writing" aria-label="The draft being written">
      <div className="draft-writing__head">
        <Spinner label="Writing the draft…" size={16} showLabel />
        <span className="muted">{`about ${draft.words} words so far`}</span>
        <Button variant="secondary" size="sm" aria-disabled={draft.stopping || undefined} onClick={() => void draft.stop()}>
          Stop
        </Button>
      </div>
      {draft.problem !== null ? (
        <p className="failure" role="alert">
          {draft.problem}
        </p>
      ) : null}
      <details className="draft-writing__preview">
        <summary>Show the text as it arrives</summary>
        <Preview text={draft.text} />
      </details>
    </section>
  );
}
