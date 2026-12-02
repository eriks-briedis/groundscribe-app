import { useEffect, useRef, useState } from 'react';

import type { ArticleSummary } from '@/api/articles';
import type { OperationSummary, TraceScope } from '@/api/traces';
import { deleteTraces } from '@/api/traces';
import { filteredPlace, listPlace } from '@/app/modelCallPlaces';
import type { Resource } from '@/app/resource';
import { Link, navigate } from '@/app/router';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';
import { EmptyState } from '@/ui/EmptyState';
import { Select } from '@/ui/Select';
import { Spinner } from '@/ui/Spinner';

import { distinctNames } from '../shared/articleNames';
import { ConfirmDialog } from '../shared/ConfirmDialog';

import { OperationRows } from './OperationRows';
import { useProjectTitles } from './useProjectTitles';
import { useTraceList } from './useTraceList';

import '../shared/screen.css';

const WHAT_IT_IS =
  'Every time GroundScribe asks a model for something, it keeps what it asked, what the model answered and what that cost. It is kept until you delete it, and only you can read it.';

const DELETE_WHAT_IT_DOES = {
  project:
    'This removes the record of every model call made for this project: what was sent, what came back and the tokens used. Your articles, sources, claims and comments are not touched. Work that is still running keeps its record until it ends.',
  account:
    'This removes the record of every model call you have made, including those of projects you deleted and tests of your model connection: what was sent, what came back and the tokens used. Articles, sources, claims and comments are not touched. Work that is still running keeps its record until it ends.',
} as const;

/** What a row says of the project it belongs to, in a list that spans them. */
function projectWords(operation: OperationSummary, titles: ReadonlyMap<string, string> | null): string | null {
  if (operation.project_id === null) return 'No project';
  if (titles === null) return null;
  return titles.get(operation.project_id) ?? 'A deleted project';
}

/** What a row of a project's list says of the article it worked on; nothing for work that is not an article's or whose article is gone. */
function articleWords(operation: OperationSummary, titles: ReadonlyMap<string, string> | null): string | null {
  if (operation.article_id === null || titles === null) return null;
  return titles.get(operation.article_id) ?? null;
}

function JobFilter({ scope, articleId }: { scope: TraceScope; articleId: string | null }) {
  return (
    <p className="trace-filter" role="status">
      Showing the model calls of one run. <Link to={listPlace(scope, articleId)}>Show all</Link>
    </p>
  );
}

/** Where the article filter has no control, because the titles of the articles could not be read, it still says the list is kept to one article. */
function UnnamedArticleFilter({ projectId, jobId }: { projectId: string; jobId: string | null }) {
  return (
    <p className="trace-filter" role="status">
      Showing the model calls of one article. <Link to={filteredPlace(projectId, { jobId, articleId: null })}>Show all articles</Link>
    </p>
  );
}

const ALL_ARTICLES = '';

/** Keeps a project's list to the model calls of one article; the run it may also be kept to stays. */
function ArticleFilter({ projectId, jobId, articleId, articles }: { projectId: string; jobId: string | null; articleId: string | null; articles: readonly ArticleSummary[] }) {
  const known = [...distinctNames(articles)].map(([value, label]) => ({ value, label }));
  // An address can name an article that is not in the project: the list says so rather than pretend to show them all.
  const options = [
    { value: ALL_ARTICLES, label: 'All articles' },
    ...known,
    ...(articleId === null || articles.some((article) => article.id === articleId) ? [] : [{ value: articleId, label: 'An article that is not in this project' }]),
  ];
  return (
    <Select
      label="Article"
      value={articleId ?? ALL_ARTICLES}
      options={options}
      onChange={(event) => navigate(filteredPlace(projectId, { jobId, articleId: event.target.value === ALL_ARTICLES ? null : event.target.value }))}
    />
  );
}

function Empty({ scope, jobId, articleId }: { scope: TraceScope; jobId: string | null; articleId: string | null }) {
  if (jobId === null && articleId !== null) {
    return (
      <EmptyState
        title="No model calls for this article yet"
        description="When GroundScribe asks a model for a draft, a check, a fix, a revision or a review of it, the call is listed here."
      />
    );
  }
  if (jobId !== null) {
    return (
      <div className="trace-empty">
        <p>No model calls were recorded for this run.</p>
        <p className="muted">
          A check with nothing to judge asks no model, and work from before traces were kept has none. <Link to={listPlace(scope, articleId)}>Show all</Link>
        </p>
      </div>
    );
  }
  return (
    <EmptyState
      title="No model calls yet"
      description="When GroundScribe asks a model for a draft, a check, a fix, a revision or a review, the call is listed here."
    />
  );
}

export interface TraceListViewProps {
  scope: TraceScope;
  /** Keeps the list to the operations of this job. */
  jobId: string | null;
  /** Keeps a project's list to the operations that worked on this article. */
  articleId: string | null;
  /** The project's articles, whose titles name the rows; `null` outside a project. If they cannot be read the list is still readable without them. */
  articles: Resource<readonly ArticleSummary[]> | null;
}

/** The operations of a project, or of everything a person owns, newest first. */
export function TraceListView({ scope, jobId, articleId, articles }: TraceListViewProps) {
  const list = useTraceList(scope, { jobId, articleId });
  const projectTitles = useProjectTitles(scope.kind === 'account');
  const known = articles?.data ?? null;
  const articleTitles = known === null ? null : new Map(known.map((article) => [article.id, article.title]));
  const [deleting, setDeleting] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const rows = useRef<HTMLDivElement>(null);
  const { firstNew } = list;

  // After "Load more" the button may be gone, so the keyboard goes on from the first row it brought in.
  useEffect(() => {
    if (firstNew === null) return;
    rows.current?.querySelector<HTMLElement>(`[data-row="${firstNew}"] a`)?.focus();
  }, [firstNew]);

  const remove = async () => {
    await deleteTraces(scope);
    setDeleting(false);
    setNotice('The traces were deleted.');
    list.reload();
  };

  const filtered = jobId !== null || articleId !== null;
  const empty = !list.loading && list.error === null && list.operations.length === 0;

  return (
    <>
      <header className="screen-head">
        <h1 className="page-title">Model calls</h1>
        <p className="screen-lead">{WHAT_IT_IS}</p>
      </header>
      {jobId === null ? null : <JobFilter scope={scope} articleId={articleId} />}
      {scope.kind === 'project' && articleId !== null && (articles?.error ?? null) !== null ? <UnnamedArticleFilter projectId={scope.projectId} jobId={jobId} /> : null}
      {notice !== null ? (
        <Banner tone="info" onDismiss={() => setNotice(null)}>
          {notice}
        </Banner>
      ) : null}
      <div className="trace-tools">
        {scope.kind === 'project' && known !== null ? (
          <ArticleFilter projectId={scope.projectId} jobId={jobId} articleId={articleId} articles={known} />
        ) : null}
        <Button variant="secondary" size="sm" onClick={list.reload}>
          Refresh
        </Button>
        {filtered || empty ? null : (
          <Button variant="secondary" size="sm" onClick={() => setDeleting(true)}>
            {scope.kind === 'project' ? 'Delete traces' : 'Delete all traces'}
          </Button>
        )}
      </div>
      {list.loading ? <Spinner label="Loading" showLabel /> : null}
      {list.error === null ? null : (
        <div role="alert" className="failure">
          <p>{list.error}</p>
          <Button onClick={list.reload}>Try again</Button>
        </div>
      )}
      {empty ? <Empty scope={scope} jobId={jobId} articleId={articleId} /> : null}
      {!list.loading && list.operations.length > 0 ? (
        <div ref={rows} className="trace-rows">
          <OperationRows scope={scope} operations={list.operations} belongsTo={scope.kind === 'account' ? (operation) => projectWords(operation, projectTitles) : (operation) => articleWords(operation, articleTitles)} />
        </div>
      ) : null}
      {list.moreError === null ? null : (
        <p role="alert" className="failure">
          {list.moreError}
        </p>
      )}
      {list.more && !list.loading ? (
        <div className="trace-more">
          <Button variant="secondary" aria-disabled={list.loadingMore || undefined} onClick={list.loadMore}>
            Load more
          </Button>
          {list.loadingMore ? <Spinner label="Loading" showLabel /> : null}
        </div>
      ) : null}
      {deleting ? (
        <ConfirmDialog
          title={scope.kind === 'project' ? 'Delete the traces of this project?' : 'Delete all your traces?'}
          consequence={DELETE_WHAT_IT_DOES[scope.kind]}
          confirmLabel="Delete traces"
          danger
          onConfirm={remove}
          onClose={() => setDeleting(false)}
        />
      ) : null}
    </>
  );
}
