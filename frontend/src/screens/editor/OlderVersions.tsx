import { Button } from '@/ui/Button';
import { Dialog } from '@/ui/Dialog';

import { RelativeTime } from '../shared/RelativeTime';

import { previewOf } from './backupPreview';
import type { Backup } from './localBackup';

interface OlderVersionsProps {
  copies: Backup[];
  /** Puts the copy in the editor, to be saved on top of the article as it is now. */
  onOpen: (copy: Backup) => void;
  /** Throws the copy away. */
  onDelete: (copy: Backup) => void;
  onClose: () => void;
}

const words = (count: number) => (count === 1 ? '1 word' : `${count} words`);

/** Every unsaved version this browser kept besides the one the banner is about; nothing leaves unless the person chooses it. */
export function OlderVersions({ copies, onOpen, onDelete, onClose }: OlderVersionsProps) {
  return (
    <Dialog
      open
      onClose={onClose}
      title="Unsaved versions in this browser"
      description="Open one to continue from it, or delete the ones you do not need. Nothing is deleted unless you choose it."
      footer={
        <Button variant="secondary" onClick={onClose}>
          Close
        </Button>
      }
    >
      <ul className="older-versions">
        {copies.map((copy) => {
          const { start, words: count } = previewOf(copy.document);
          return (
            <li key={copy.key} className="older-version">
              <div className="older-version__about">
                <span className="older-version__meta">
                  <RelativeTime at={copy.storedAt} /> · {words(count)}
                </span>
                <span className="older-version__start">{start}</span>
              </div>
              <div className="older-version__actions">
                <Button variant="secondary" onClick={() => onOpen(copy)}>
                  Open this version
                </Button>
                <Button variant="quiet" onClick={() => onDelete(copy)}>
                  Delete
                </Button>
              </div>
            </li>
          );
        })}
      </ul>
    </Dialog>
  );
}
