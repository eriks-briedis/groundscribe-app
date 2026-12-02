import { useMemo, useRef, useState } from 'react';

import { refOf, type ArticleRef, type OpenedDocument, type StoredDocument } from '@/api/articles';
import { PageLayout } from '@/app/layouts';
import { buildPath, usePageTitle } from '@/app/router';
import { EditorErrorBoundary, countTodoMarkers, documentToMarkdown, type DocumentJSON } from '@/editor';
import { Button } from '@/ui/Button';
import { Checkbox } from '@/ui/Checkbox';
import { RadioGroup, type RadioOption } from '@/ui/Radio';

import { useArticleHeader } from '../articles/useArticleHeader';
import { UnsavedChangesNotice } from '../shared/UnsavedChangesNotice';

import { ExportActions } from './ExportActions';
import { exportFileName } from './exportFileName';
import { ExportPreview } from './ExportPreview';
import { footnotesFor } from './footnotes';
import { OpenItems } from './OpenItems';
import { useExportClaims, type ExportClaims } from './useExportClaims';

import '../shared/screen.css';
import './export.css';

// The contract can only say "a JSON object" for a document; the editor types the same tree and checks it on load.
const asDocument = (stored: StoredDocument) => stored as unknown as DocumentJSON;

type Annotations = 'leave-out' | 'footnotes';

const FOOTNOTES_DESCRIPTION: Record<ExportClaims['status'], string> = {
  loading: 'Loading evidence…',
  ready: 'Each linked claim gets a footnote with the source file and location.',
  failed: 'Evidence could not be loaded, so footnotes are unavailable.',
};

/** Footnotes need the claims; until they are read, the plain export is all there is. */
function annotationOptions(status: ExportClaims['status']): readonly RadioOption<Annotations>[] {
  return [
    { value: 'leave-out', label: 'Leave out', description: 'Clean prose only. Highlights and source links stay in GroundScribe.' },
    { value: 'footnotes', label: 'Add as footnotes', description: FOOTNOTES_DESCRIPTION[status], disabled: status !== 'ready' },
  ];
}

/** What the TODO option keeps or drops, and how much of it the article has. */
function todoDescription(count: number): string {
  const held = count === 0 ? 'There are none in the article.' : `${count} TODO ${count === 1 ? 'marker' : 'markers'} in the article.`;
  return `Lines that start with TODO: and markers written as [TODO: …] stay in the file. ${held}`;
}

function ExportBody({ opened, article }: { opened: OpenedDocument; article: ArticleRef }) {
  const { article: stored, revision } = opened;
  const [includeTodos, setIncludeTodos] = useState(true);
  const [annotations, setAnnotations] = useState<Annotations>('leave-out');
  const claims = useExportClaims(article);
  const footnotes = annotations === 'footnotes' && claims.status === 'ready';
  const todos = useMemo(() => countTodoMarkers(asDocument(opened.document)), [opened.document]);
  const preview = useRef<HTMLPreElement>(null);
  const fileName = exportFileName(stored.title);
  const markdown = useMemo(
    () =>
      documentToMarkdown(asDocument(opened.document), {
        includeTodos,
        ...(footnotes ? { footnotes: footnotesFor(claims.claims) } : {}),
      }),
    [opened.document, includeTodos, footnotes, claims.claims],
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
        <div className="card export__fieldset">
          <RadioGroup legend="Evidence annotations" options={annotationOptions(claims.status)} value={annotations} onChange={setAnnotations} />
          {claims.status === 'failed' ? (
            <div>
              <Button variant="quiet" size="sm" onClick={claims.retry}>
                Try again
              </Button>
            </div>
          ) : null}
        </div>
        <fieldset className="card export__fieldset">
          <legend>Also include</legend>
          <Checkbox
            label="Visible TODO markers"
            description={todoDescription(todos)}
            checked={includeTodos}
            onChange={(event) => setIncludeTodos(event.target.checked)}
          />
        </fieldset>
        <OpenItems article={article} findings={stored.findings} />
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
  const { article, revision } = opened;
  const ref = useMemo(() => refOf(article), [article.project_id, article.id]);
  const header = useArticleHeader(ref, 'export', article.title);
  usePageTitle(`${article.title} — export`);

  return (
    <PageLayout
      width={1320}
      project={header}
      actions={
        <>
          <span className="muted">Saved, revision {revision.ordinal}</span>
          <Button href={buildPath('/projects/:projectId/articles/:articleId/editor', { ...ref })} variant="outline">
            Back to editor
          </Button>
        </>
      }
    >
      <UnsavedChangesNotice article={ref} />
      <EditorErrorBoundary document={asDocument(opened.document)}>
        <ExportBody opened={opened} article={ref} />
      </EditorErrorBoundary>
    </PageLayout>
  );
}
