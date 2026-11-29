import { Button } from '@/ui/Button';
import { Icon } from '@/ui/Icon';
import { Spinner } from '@/ui/Spinner';

import { formatSize } from './describe';
import type { Upload } from './useUploadQueue';

interface UploadRowProps {
  upload: Upload;
  onTryAgain: (id: string) => void;
  onRemove: (id: string) => void;
}

/** A file on its way to the server, or one the server did not take. */
export function UploadRow({ upload, onTryAgain, onRemove }: UploadRowProps) {
  return (
    <li className="source-row">
      <div className="source-row__about">
        <span className="source-row__name">{upload.name}</span>
        <span className="source-row__role">{formatSize(upload.size)}</span>
      </div>
      {upload.error === null ? (
        <span className="source-status">
          <Spinner label="Uploading…" showLabel />
        </span>
      ) : (
        <>
          <span className="source-status" role="alert">
            <span className="source-status__line source-status__line--strong">
              <Icon name="warning" />
              Not added
            </span>
            <span className="source-status__detail">{upload.error}</span>
          </span>
          <div className="source-row__actions">
            <Button variant="quiet" size="sm" aria-label={`Try again with ${upload.name}`} onClick={() => onTryAgain(upload.id)}>
              Try again
            </Button>
            <Button variant="quiet" size="sm" aria-label={`Remove ${upload.name}`} onClick={() => onRemove(upload.id)}>
              Remove
            </Button>
          </div>
        </>
      )}
    </li>
  );
}
