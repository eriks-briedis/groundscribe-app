import type { ReactNode } from 'react';

import './components.css';

export interface SectionProps {
  title: ReactNode;
  children: ReactNode;
  /** Open on first paint. */
  open?: boolean;
  /** A word or two beside the title while closed: a count or a state. */
  note?: ReactNode;
}

/**
 * One collapsible section of a page.
 *
 * A native `<details>`, so the content stays in the document while closed (the
 * browser's find-in-page still reaches it) and keyboard behaviour is built in.
 */
export function Section({ title, children, open = false, note }: SectionProps) {
  return (
    <details className="card section" open={open}>
      <summary className="section__summary">
        <h2>{title}</h2>
        {note ? <span className="section__note">{note}</span> : null}
      </summary>
      <div className="section__body">{children}</div>
    </details>
  );
}
