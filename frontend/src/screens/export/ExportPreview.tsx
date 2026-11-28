import type { Ref } from 'react';

interface ExportPreviewProps {
  fileName: string;
  markdown: string;
  ref: Ref<HTMLPreElement>;
}

/** The file as it will be written, in the file's own characters. */
export function ExportPreview({ fileName, markdown, ref }: ExportPreviewProps) {
  return (
    <div className="export-preview">
      <div className="export-preview__head">
        <span className="export-preview__name">{fileName}</span>
        <span className="muted">Preview of the exported file</span>
      </div>
      {markdown === '' ? <p className="export-preview__empty">This article is empty.</p> : null}
      {/* Focusable so that a keyboard can scroll it. */}
      <pre ref={ref} className="export-preview__text" role="region" tabIndex={0} aria-label={`Contents of ${fileName}`}>
        {markdown}
      </pre>
    </div>
  );
}
