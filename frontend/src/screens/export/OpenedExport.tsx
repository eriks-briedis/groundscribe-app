import { useMemo, useRef, useState } from 'react';

import type { OpenedDocument, StoredDocument } from '@/api/projects';
import { PageLayout } from '@/app/layouts';
import { buildPath, usePageTitle } from '@/app/router';
import { EditorErrorBoundary, documentToMarkdown, type DocumentJSON } from '@/editor';
import { Button } from '@/ui/Button';
import { Checkbox } from '@/ui/Checkbox';

import { UnsavedChangesNotice } from '../shared/UnsavedChangesNotice';

import { ExportActions } from './ExportActions';
import { exportFileName } from './exportFileName';
import { ExportPreview } from './ExportPreview';

import '../shared/screen.css';
import './export.css';

// The contract can only say "a JSON object" for a document; the editor types the same tree and checks it on load.
const asDocument = (stored: StoredDocument) => stored as unknown as DocumentJSON;

function ExportBody({ opened }: { opened: OpenedDocument }) {
  const { project, revision } = opened;
  const [includeTodos, setIncludeTodos] = useState(true);
  const preview = useRef<HTMLPreElement>(null);
  const fileName = exportFileName(project.title);
  const markdown = useMemo(
    () => documentToMarkdown(asDocument(opened.document), { includeTodos }),
    [opened.document, includeTodos],
  );

  return (
    <div className="export">
      <div className="export__options">
        <header className="screen-head">
          <h1 className="page-title">Export</h1>
          <p className="screen-lead">
            Markdown, from revision {revision.ordinal}. No model call, no score and no approval step.
          </p>
        </header>
        <fieldset className="card export__fieldset">
          <legend>Also include</legend>
          <Checkbox
            label="Visible TODO markers"
            description="Lines that start with TODO: stay in the file."
            checked={includeTodos}
            onChange={(event) => setIncludeTodos(event.target.checked)}
          />
        </fieldset>
        <p className="muted">
          Markdown cannot keep empty lines between paragraphs or a line break at the very end of a paragraph; they are
          left out.
        </p>
        <ExportActions fileName={fileName} markdown={markdown} preview={preview} />
      </div>
      <ExportPreview ref={preview} fileName={fileName} markdown={markdown} />
    </div>
  );
}

/** An article that has been opened for export: its options, and the file they make. */
export function OpenedExport({ opened }: { opened: OpenedDocument }) {
  const { project, revision } = opened;
  usePageTitle(`${project.title} — export`);

  return (
    <PageLayout
      width={1320}
      project={{ id: project.id, title: project.title }}
      actions={
        <>
          <span className="muted">Saved, revision {revision.ordinal}</span>
          <Button href={buildPath('/projects/:projectId/editor', { projectId: project.id })} variant="outline">
            Back to editor
          </Button>
        </>
      }
    >
      <UnsavedChangesNotice projectId={project.id} />
      <EditorErrorBoundary document={asDocument(opened.document)}>
        <ExportBody opened={opened} />
      </EditorErrorBoundary>
    </PageLayout>
  );
}
