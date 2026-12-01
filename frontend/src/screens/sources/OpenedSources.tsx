import { useEffect, useRef, useState } from 'react';

import type { Project } from '@/api/projects';
import type { Source } from '@/api/sources';
import { PageLayout } from '@/app/layouts';
import { buildPath, navigate, usePageTitle, useRoute } from '@/app/router';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';
import { Spinner } from '@/ui/Spinner';

import { ConfirmDialog } from '../shared/ConfirmDialog';
import { appendTableToArticle } from '../tables/appendTable';
import { TableFromSourceDialog } from '../tables/TableFromSourceDialog';

import { PasteDialog } from './PasteDialog';
import { take } from './pendingUploads';
import { readSelection, selectedSource, selectionSearch } from './selection';
import { SourceDropZone } from './SourceDropZone';
import { SourceList } from './SourceList';
import { SourceViewer } from './SourceViewer';
import { describeBatch } from './uploadReport';
import { useArticleFromDraft } from './useArticleFromDraft';
import { useProjectSources } from './useProjectSources';

import '../shared/screen.css';
import './sources.css';

/** Whether too little of an element is on screen to notice that it changed. */
function isOutOfSight(element: HTMLElement): boolean {
  const { top, bottom } = element.getBoundingClientRect();
  return bottom <= 0 || top >= window.innerHeight * 0.6;
}

/** The sources of a project that has been opened: add them, see how reading them went, and read what was read. */
export function OpenedSources({ project }: { project: Project }) {
  const sources = useProjectSources(project.id);
  const draft = useArticleFromDraft(project.id);
  const [pasting, setPasting] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const viewer = useRef<HTMLElement>(null);
  // Counts the times a source was asked for by name, so asking for the one already shown brings it into view too.
  const [asked, setAsked] = useState(0);
  // True once the viewer was found under the list instead of beside it: then it offers the way back.
  const [below, setBelow] = useState(false);
  // The list a source was removed from. The button that asked is gone with its row once the new list is drawn.
  const [removedFrom, setRemovedFrom] = useState<Source[] | null>(null);
  // The table of a source the writer is choosing columns and rows of, for the article.
  const [tableOf, setTableOf] = useState<{ source: Source; index: number } | null>(null);
  const { pathname, search } = useRoute();
  const selection = readSelection(search);
  const selected = selectedSource(sources.sources, selection);
  const named = selected !== null && selected.id === selection.sourceId;
  usePageTitle(`${project.title} — sources`);

  useEffect(() => {
    if (removedFrom === null || sources.sources === removedFrom) return;
    heading.current?.focus();
    setRemovedFrom(null);
  }, [removedFrom, sources.sources]);
  const commands = {
    ...sources,
    remove: async (sourceId: string) => {
      await sources.remove(sourceId);
      setRemovedFrom(sources.sources);
    },
  };

  // Files dropped on the Projects screen were handed over with the project; sending them is this screen's job.
  const { add } = sources;
  useEffect(() => add(take(project.id)), [project.id, add]);

  const select = (source: Source) => {
    navigate(`${pathname}${selectionSearch(source.id)}`, { replace: true });
    setAsked((count) => count + 1);
  };
  // On a narrow window the viewer sits under the list, out of sight: the text asked for is brought to the reader.
  useEffect(() => {
    const element = viewer.current;
    if (asked === 0 || element === null) return;
    const hidden = isOutOfSight(element);
    setBelow(hidden);
    if (!hidden) return;
    element.scrollIntoView({ block: 'start' });
    element.focus({ preventScroll: true });
  }, [asked]);
  const backToList = () => {
    heading.current?.scrollIntoView({ block: 'start' });
    heading.current?.focus({ preventScroll: true });
  };
  const selectRevision = (ordinal: number) => {
    if (selected) navigate(`${pathname}${selectionSearch(selected.id, ordinal)}`, { replace: true });
  };

  return (
    <PageLayout width={1360} project={{ id: project.id, title: project.title }}>
      <div className="sources-page">
        <div className="sources-main">
          <header className="screen-head">
            <h1 ref={heading} tabIndex={-1} className="page-title">
              Sources
            </h1>
            <p className="screen-lead">
              Notes, documents, result files, or a draft you already wrote. Originals are kept unchanged and private to your account.
            </p>
          </header>
          <SourceDropZone variant="large" onFiles={sources.add} onPaste={() => setPasting(true)} />
          {/* The rows show each file's state; this says how a run of files came out, once it is over. */}
          <p role="status" className="visually-hidden">
            {describeBatch(sources.batch, sources.uploads.filter((upload) => upload.error !== null).length)}
          </p>
          {sources.error !== null ? (
            <Banner
              tone="error"
              title="The sources could not be loaded."
              actions={
                <Button variant="secondary" onClick={sources.reload}>
                  Try again
                </Button>
              }
            >
              {sources.error}
            </Banner>
          ) : null}
          {draft.problem !== null ? <Banner tone="error">{draft.problem}</Banner> : null}
          {sources.loading ? <Spinner label="Loading the sources" showLabel /> : null}
          <SourceList
            projectId={project.id}
            sources={sources}
            selectedId={selected?.id ?? null}
            commands={commands}
            onSelect={select}
            onOpenAsArticle={(source) => void draft.start(source)}
          />
          {sources.sources.length > 0 || sources.uploads.length > 0 ? (
            <div className="sources-next">
              <span className="muted">Processing continues in the background and needs no model. You can start writing now.</span>
              <Button variant="primary" size="xl" href={buildPath('/projects/:projectId/editor', { projectId: project.id })}>
                Open editor
              </Button>
            </div>
          ) : null}
        </div>
        {selected ? (
          <SourceViewer
            ref={viewer}
            onBack={below ? backToList : null}
            projectId={project.id}
            source={selected}
            revision={named ? selection.revision : null}
            at={named ? selection.at : null}
            onSelectRevision={selectRevision}
            onInsertTable={(index) => setTableOf({ source: selected, index })}
          />
        ) : null}
      </div>
      {tableOf ? (
        <TableFromSourceDialog
          projectId={project.id}
          sources={[tableOf.source]}
          initial={{ sourceId: tableOf.source.id, tableIndex: tableOf.index }}
          onInsert={(table) => appendTableToArticle(project.id, table)}
          onClose={() => setTableOf(null)}
        />
      ) : null}
      {pasting ? <PasteDialog onPaste={sources.paste} onClose={() => setPasting(false)} /> : null}
      {draft.asking ? (
        <ConfirmDialog
          title="Replace the article with this draft?"
          consequence="The current text stays in the version history and can be restored."
          confirmLabel="Replace the article"
          onConfirm={draft.confirm}
          onClose={draft.cancel}
        />
      ) : null}
    </PageLayout>
  );
}
