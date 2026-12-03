import { useId, useRef, useState, type ReactNode } from 'react';

import { Button } from '@/ui/Button';

import { useCopy } from '../shared/useCopy';

/** Text in a box that wraps and scrolls inside itself, so that a long one does not stretch the page. */
export function TextBox({ text }: { text: string }) {
  return (
    <pre className="payload__text scroll-box" tabIndex={0}>
      {text}
    </pre>
  );
}

export interface PayloadBlockProps {
  title: string;
  /** What the block shows, and the text Copy puts on the clipboard for it. */
  readable: { view: ReactNode; text: string };
  /**
   * The value as the JSON it was stored as. Given only when `readable` is something else than that, and then it is
   * built when the writer asks for it, not before.
   */
  rawJson?: () => string;
  /** Said under the block: a payload that was cut, or that has had secrets taken out. */
  notes?: readonly string[];
}

/** One stored payload: its heading, the readable form, a Copy button, and where it differs from the JSON a way to see that. */
export function PayloadBlock({ title, readable, rawJson, notes = [] }: PayloadBlockProps) {
  const [raw, setRaw] = useState(false);
  const shown = useRef<HTMLDivElement>(null);
  const headingId = useId();
  const { message, copy } = useCopy();
  const rawText = raw && rawJson ? rawJson() : null;

  return (
    <section className="payload" aria-labelledby={headingId}>
      <div className="payload__head">
        <h3 id={headingId} className="payload__title">
          {title}
        </h3>
        <div className="payload__tools">
          {rawJson ? (
            <Button variant="quiet" size="sm" aria-pressed={raw} onClick={() => setRaw(!raw)}>
              Raw JSON
            </Button>
          ) : null}
          <Button variant="quiet" size="sm" aria-label={`Copy ${title.toLowerCase()}`} onClick={() => void copy(rawText ?? readable.text, shown)}>
            Copy
          </Button>
        </div>
      </div>
      <div ref={shown}>{rawText === null ? readable.view : <TextBox text={rawText} />}</div>
      <p className="muted payload__note" role="status">
        {message}
      </p>
      {notes.map((note) => (
        <p key={note} className="muted payload__note">
          {note}
        </p>
      ))}
    </section>
  );
}
