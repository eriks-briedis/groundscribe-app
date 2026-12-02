import { useEffect, useRef, useState } from 'react';

import { deleteArticle, duplicateArticle, listArticles, renameArticle, type ArticleSummary } from '@/api/articles';
import { ApiError } from '@/api/client';
import { getProject, renameProject, type Project } from '@/api/projects';
import { PageLayout } from '@/app/layouts';
import { NotFoundScreen } from '@/app/NotFound';
import { useResource } from '@/app/resource';
import { useSession } from '@/app/session';
import { buildPath, navigate, usePageTitle } from '@/app/router';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';
import { EmptyState } from '@/ui/EmptyState';

import { forgetDeletedArticle } from '../editor/forgetDeleted';
import { ConfirmDialog } from '../shared/ConfirmDialog';
import { PendingPage } from '../shared/PendingPage';
import { FilePickerButton } from '../sources/FilePickerButton';
import { stash } from '../sources/pendingUploads';
import { SourceDropZone } from '../sources/SourceDropZone';

import { ArticleRow } from './ArticleRow';
import { ProjectName } from './ProjectName';
import { useCreateArticle, type ArticleCreation } from './useCreateArticle';

import '../shared/screen.css';
import './articles.css';

function NewArticleButton({ creation }: { creation: ArticleCreation }) {
  return (
    <Button variant="primary" aria-disabled={creation.busy} onClick={() => void creation.create()}>
      {creation.busy ? 'Creating…' : 'New article'}
    </Button>
  );
}

function sources(count: number): string {
  if (count === 0) return 'No sources yet.';
  return count === 1 ? '1 source' : `${count} sources`;
}

interface OpenedProjectProps {
  project: Project;
  list: ArticleSummary[];
  /** Reads the project and its articles again. */
  reload: () => void;
  /** Why the last reading again failed, when it did: what is shown is then as it was. */
  refreshProblem: string | null;
}

/** A project that has been opened: its articles, and the sources they share. */
function OpenedProject({ project, list, reload, refreshProblem }: OpenedProjectProps) {
  const projectId = project.id;
  const { user } = useSession();
  const creation = useCreateArticle(projectId);
  const [pending, setPending] = useState<ArticleSummary | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  // The article being copied. State lags a render behind a click; the ref is what stops a double click from making two copies.
  const [duplicating, setDuplicating] = useState<string | null>(null);
  const duplicateRunning = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  // The list an article was deleted from. The button that asked is gone with its row once the new list is drawn.
  const [deletedFrom, setDeletedFrom] = useState<ArticleSummary[] | null>(null);
  usePageTitle(project.title);

  useEffect(() => {
    if (deletedFrom === null || list === deletedFrom) return;
    heading.current?.focus();
    setDeletedFrom(null);
  }, [deletedFrom, list]);

  const renameThis = async (title: string) => {
    await renameProject(projectId, title);
    reload();
  };

  const rename = async (article: ArticleSummary, title: string) => {
    await renameArticle({ projectId, articleId: article.id }, title);
    reload();
  };

  const duplicate = async (article: ArticleSummary) => {
    if (duplicateRunning.current) return;
    duplicateRunning.current = true;
    setDuplicating(article.id);
    setProblem(null);
    try {
      await duplicateArticle({ projectId, articleId: article.id });
      reload();
    } catch (failure) {
      setProblem(failure instanceof ApiError ? failure.detail : String(failure));
    } finally {
      duplicateRunning.current = false;
      setDuplicating(null);
    }
  };

  const remove = async (article: ArticleSummary) => {
    await deleteArticle({ projectId, articleId: article.id });
    if (user !== null) forgetDeletedArticle(user.id, { projectId, articleId: article.id });
    setPending(null);
    setDeletedFrom(list);
    reload();
  };

  // The files cannot travel in the address; the Sources screen takes them from here and sends them.
  const addSources = (files: readonly File[]) => {
    stash(projectId, files);
    navigate(buildPath('/projects/:projectId/sources', { projectId }));
  };

  const sourcesPage = buildPath('/projects/:projectId/sources', { projectId });

  return (
    <SourceDropZone variant="page" overlayText="Drop to add as sources" onFiles={addSources}>
      <PageLayout project={{ id: projectId, name: project.title }}>
        <header className="screen-head">
          <h1 className="page-title">
            <ProjectName name={project.title} onRename={renameThis} />
          </h1>
          <p className="screen-lead">The articles of a project share its sources. Each one uses the sources it needs.</p>
        </header>
        <div className="project-page">
          <section className="project-page__articles" aria-labelledby="articles-heading">
            <div className="project-page__head">
              <h2 id="articles-heading" ref={heading} tabIndex={-1}>
                Articles
              </h2>
              <NewArticleButton creation={creation} />
            </div>
            {creation.problem ? <Banner tone="error">{creation.problem}</Banner> : null}
            {problem ? <Banner tone="error" onDismiss={() => setProblem(null)}>{problem}</Banner> : null}
            {refreshProblem ? (
              <Banner
                tone="error"
                title="This page could not be brought up to date."
                actions={
                  <Button variant="secondary" onClick={reload}>
                    Try again
                  </Button>
                }
              >
                {refreshProblem}
              </Banner>
            ) : null}
            {list.length === 0 ? (
              <EmptyState
                title="No articles yet."
                description="Start with an empty page. Your sources are here for it to draw on."
                action={<NewArticleButton creation={creation} />}
              />
            ) : (
              <ul className="article-list" aria-label="Articles">
                {list.map((article) => (
                  <ArticleRow
                    key={article.id}
                    article={article}
                    duplicating={duplicating === article.id}
                    onRename={rename}
                    onDuplicate={(chosen) => void duplicate(chosen)}
                    onDelete={setPending}
                  />
                ))}
              </ul>
            )}
          </section>
          <section className="card project-page__sources" aria-labelledby="sources-heading">
            <h2 id="sources-heading">Sources</h2>
            <p className="muted">{sources(project.source_count)}</p>
            <div className="project-page__source-actions">
              <FilePickerButton label="Add sources" multiple variant="secondary" onFiles={addSources} />
              <Button href={sourcesPage} variant="outline">
                Open Sources
              </Button>
            </div>
          </section>
        </div>
        {pending ? (
          <ConfirmDialog
            title="Delete this article?"
            consequence="The article, all of its versions, its claims and its comments are deleted. The project's sources stay. This cannot be undone."
            confirmLabel="Delete article"
            danger
            onConfirm={() => remove(pending)}
            onClose={() => setPending(null)}
          />
        ) : null}
      </PageLayout>
    </SourceDropZone>
  );
}

export function ProjectScreen({ projectId }: { projectId: string }) {
  const project = useResource(() => getProject(projectId), [projectId]);
  const articles = useResource(() => listArticles(projectId), [projectId]);

  if (project.errorStatus === 404 || articles.errorStatus === 404) return <NotFoundScreen />;
  if (project.data === null || articles.data === null) {
    return (
      <PendingPage
        opening="Opening the project"
        failure="This project could not be opened."
        error={project.error ?? articles.error}
        onRetry={() => {
          project.reload();
          articles.reload();
        }}
      />
    );
  }
  return (
    <OpenedProject
      project={project.data}
      list={articles.data}
      refreshProblem={project.error ?? articles.error}
      reload={() => {
        project.reload();
        articles.reload();
      }}
    />
  );
}
