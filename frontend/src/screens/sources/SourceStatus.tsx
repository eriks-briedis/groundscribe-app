import type { SourceRevision } from '@/api/sources';
import { Icon } from '@/ui/Icon';
import { Spinner } from '@/ui/Spinner';

import { passageCount, readyText } from './describe';

/** How reading a file went: an icon and words, never the icon alone. */
export function SourceStatus({ revision }: { revision: SourceRevision }) {
  switch (revision.status) {
    case 'processing':
      return (
        <span className="source-status">
          <Spinner label="Reading…" showLabel />
        </span>
      );
    case 'ready':
      return (
        <span className="source-status">
          <span className="source-status__line">
            <Icon name="check" />
            {readyText(revision.locator_kind)}
          </span>
          <span className="source-status__detail">{passageCount(revision.segment_count)}</span>
        </span>
      );
    case 'unreadable':
      return (
        <span className="source-status">
          <span className="source-status__line source-status__line--strong">
            <Icon name="not-readable" />
            Not readable
          </span>
          {revision.status_detail ? <span className="source-status__detail">{revision.status_detail}</span> : null}
        </span>
      );
    case 'failed':
      return (
        <span className="source-status">
          <span className="source-status__line source-status__line--strong">
            <Icon name="warning" />
            Could not be processed
          </span>
          {revision.status_detail ? <span className="source-status__detail">{revision.status_detail}</span> : null}
        </span>
      );
  }
}
