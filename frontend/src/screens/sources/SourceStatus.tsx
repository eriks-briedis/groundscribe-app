import type { ReactNode } from 'react';

import type { SourceRevision } from '@/api/sources';
import { Icon } from '@/ui/Icon';
import { Spinner } from '@/ui/Spinner';

import { passageCount, readyText } from './describe';

function Reading({ revision }: { revision: SourceRevision }): ReactNode {
  switch (revision.status) {
    case 'processing':
      return <Spinner label="Reading…" showLabel live={false} />;
    case 'ready':
      return (
        <>
          <span className="source-status__line">
            <Icon name="check" />
            {readyText(revision.locator_kind)}
          </span>
          <span className="source-status__detail">{passageCount(revision.segment_count)}</span>
        </>
      );
    case 'unreadable':
      return (
        <>
          <span className="source-status__line source-status__line--strong">
            <Icon name="not-readable" />
            Not readable
          </span>
          {revision.status_detail ? <span className="source-status__detail">{revision.status_detail}</span> : null}
        </>
      );
    case 'failed':
      return (
        <>
          <span className="source-status__line source-status__line--strong">
            <Icon name="warning" />
            Could not be processed
          </span>
          {revision.status_detail ? <span className="source-status__detail">{revision.status_detail}</span> : null}
        </>
      );
  }
}

/**
 * How reading a file went: an icon and words, never the icon alone.
 *
 * It is a live region from the first, so that "Reading…" turning into the result is said. The
 * file's name leads the hidden part, as the row it sits in is not read out with it.
 */
export function SourceStatus({ revision, name }: { revision: SourceRevision; name: string }) {
  return (
    <span className="source-status" role="status">
      <span className="visually-hidden">{`${name}: `}</span>
      <Reading revision={revision} />
    </span>
  );
}
