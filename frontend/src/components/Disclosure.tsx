import { useId, useState, type ReactNode } from 'react';

import './components.css';

export interface DisclosureProps {
  summary: ReactNode;
  children: ReactNode;
  defaultOpen?: boolean;
}

/**
 * Summary first, detail on request.
 *
 * The body is not rendered while closed, so use it for content that is heavy
 * and optional. For a page section that must stay findable with the browser's
 * search, use `Section`.
 */
export function Disclosure({ summary, children, defaultOpen = false }: DisclosureProps) {
  const [expanded, setExpanded] = useState(defaultOpen);
  const bodyId = useId();

  return (
    <div className="disclosure">
      <button
        type="button"
        className="disclosure__summary"
        aria-expanded={expanded}
        aria-controls={expanded ? bodyId : undefined}
        onClick={() => setExpanded((value) => !value)}
      >
        <span aria-hidden="true">{expanded ? '▾' : '▸'}</span> {summary}
      </button>
      {expanded ? (
        <div className="disclosure__body" id={bodyId}>
          {children}
        </div>
      ) : null}
    </div>
  );
}
