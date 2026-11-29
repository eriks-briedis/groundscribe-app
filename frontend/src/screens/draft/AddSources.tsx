import { useState } from 'react';

import { Button } from '@/ui/Button';

import { FilePickerButton } from '../sources/FilePickerButton';
import { PasteDialog } from '../sources/PasteDialog';
import { describeBatch } from '../sources/uploadReport';
import type { ProjectSources } from '../sources/useProjectSources';

/** The same ways to add a source as the editor's rail: pick files, or paste text. Files may also be dropped anywhere on the page. */
export function AddSources({ sources }: { sources: ProjectSources }) {
  const [pasting, setPasting] = useState(false);
  const failed = sources.uploads.filter((upload) => upload.error !== null).length;

  return (
    <div className="draft-add">
      <div className="draft-add__buttons">
        <FilePickerButton label="Add sources" multiple variant="secondary" size="sm" onFiles={sources.add} />
        <Button variant="quiet" size="sm" onClick={() => setPasting(true)}>
          Paste text
        </Button>
      </div>
      <p role="status" className="muted draft-add__report">
        {describeBatch(sources.batch, failed)}
      </p>
      {pasting ? <PasteDialog onPaste={sources.paste} onClose={() => setPasting(false)} /> : null}
    </div>
  );
}
