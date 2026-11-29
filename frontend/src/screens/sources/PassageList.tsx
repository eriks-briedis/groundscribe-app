import { useEffect, useRef } from 'react';

import type { Segment } from '@/api/sources';

import { isFixedWidth, locatorLabel } from './describe';

interface PassageListProps {
  segments: readonly Segment[];
  /** Ordinals of the passages that are new or changed in this revision. */
  changed: ReadonlySet<number>;
  /** The passage a link pointed at: marked, and scrolled to. */
  current: number | null;
}

/** The text of a revision as its passages, each with where it is in the original. */
export function PassageList({ segments, changed, current }: PassageListProps) {
  const target = useRef<HTMLLIElement>(null);
  const loaded = segments.length > 0;

  useEffect(() => {
    if (loaded) target.current?.scrollIntoView({ block: 'center' });
  }, [loaded, current]);

  return (
    <ol className="passages">
      {segments.map((segment) => {
        const isCurrent = segment.ordinal === current;
        const classes = [
          'passage',
          changed.has(segment.ordinal) ? 'passage--changed' : '',
          isCurrent ? 'passage--current' : '',
        ].filter(Boolean);
        return (
          <li
            key={segment.ordinal}
            ref={isCurrent ? target : undefined}
            className={classes.join(' ')}
            aria-current={isCurrent ? 'true' : undefined}
          >
            <span className="passage__where">{locatorLabel(segment.locator)}</span>
            <span
              className={[
                'passage__text',
                isFixedWidth(segment) ? 'passage__text--fixed' : '',
                segment.kind === 'heading' ? 'passage__text--heading' : '',
              ]
                .filter(Boolean)
                .join(' ')}
            >
              {segment.text}
            </span>
          </li>
        );
      })}
    </ol>
  );
}
