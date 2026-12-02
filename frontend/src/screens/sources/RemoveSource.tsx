import { getSource, type Source, type SourceDetail } from '@/api/sources';
import { useResource } from '@/app/resource';

import { ConfirmDialog } from '../shared/ConfirmDialog';

/** What removing the source does, and to which articles: no article is changed, but the claims and tables that rest on it are. */
function consequence({ used_by: usedBy }: SourceDetail): string {
  const deleted = 'The file and its earlier revisions are deleted from this project.';
  if (usedBy.length === 0) return `${deleted} No article is changed.`;
  const titles = usedBy.map((article) => article.title).join(', ');
  return `${deleted} Used by: ${titles}. Evidence linked from this source is removed, so their claims that relied on it will need rechecking, and their tables copied from it will say the source is gone. The text of the articles is not changed.`;
}

interface RemoveSourceProps {
  projectId: string;
  source: Source;
  onConfirm: () => Promise<void>;
  onClose: () => void;
}

/** Asks before a source is removed, once it is known which articles rest on it: the list of sources does not say. */
export function RemoveSource({ projectId, source, onConfirm, onClose }: RemoveSourceProps) {
  const detail = useResource(() => getSource(projectId, source.id), [projectId, source.id]);
  const says =
    detail.data !== null
      ? consequence(detail.data)
      : detail.error !== null
        ? `Which articles use it could not be read: ${detail.error} Close this and try again.`
        : 'Checking which articles use it…';
  return (
    <ConfirmDialog
      title="Remove this source?"
      consequence={says}
      confirmLabel="Remove source"
      danger
      pending={detail.data === null}
      onConfirm={onConfirm}
      onClose={onClose}
    />
  );
}
