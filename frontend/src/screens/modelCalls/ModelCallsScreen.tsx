import type { ReactNode } from 'react';

import type { ArticleSummary } from '@/api/articles';
import { getProject } from '@/api/projects';
import type { TraceScope } from '@/api/traces';
import { PageLayout, SettingsLayout } from '@/app/layouts';
import { NotFoundScreen } from '@/app/NotFound';
import { jobInSearch } from '@/app/modelCallPlaces';
import { useResource, type Resource } from '@/app/resource';
import { buildPath, useRoute } from '@/app/router';
import { Button } from '@/ui/Button';

import { PendingPage } from '../shared/PendingPage';

import { CallView } from './CallView';
import { OperationView } from './OperationView';
import { TraceListView } from './TraceListView';
import { useKeptArticle } from './useKeptArticle';
import { useProjectArticles } from './useProjectArticles';

import '../shared/screen.css';
import './modelCalls.css';

/** Which of the three pages is shown. */
export type ModelCallsPage = { name: 'list' } | { name: 'operation'; operationId: string } | { name: 'call'; operationId: string; callId: string };

/** The articles of the project whose page it is; an account's pages have none. */
type ProjectArticles = Resource<readonly ArticleSummary[]> | null;

function Page({ scope, page, articles }: { scope: TraceScope; page: ModelCallsPage; articles: ProjectArticles }) {
  const { search } = useRoute();
  const articleId = useKeptArticle(scope);
  if (page.name === 'operation') return <OperationView scope={scope} operationId={page.operationId} />;
  if (page.name === 'call') return <CallView scope={scope} operationId={page.operationId} callId={page.callId} />;
  return <TraceListView scope={scope} jobId={jobInSearch(search)} articleId={articleId} articles={articles} />;
}

function WhatIsKept() {
  return (
    <>
      <section className="card aside-card">
        <h2>What is kept</h2>
        <ul>
          <li>What was sent to the model, word for word</li>
          <li>What it answered, and the data read from the answer</li>
          <li>The model, the prompt template and its version</li>
          <li>Tokens, timings and each retry</li>
        </ul>
      </section>
      <section className="card aside-card">
        <h2>What is not</h2>
        <ul>
          <li>Your API key, or anything shaped like a secret: it is taken out before anything is stored</li>
          <li>Prices: only tokens are counted</li>
        </ul>
      </section>
    </>
  );
}

/** The model calls of everything the person owns, in Settings. */
export function AccountModelCalls({ page }: { page: ModelCallsPage }) {
  return (
    <SettingsLayout aside={page.name === 'list' ? <WhatIsKept /> : undefined}>
      <Page scope={{ kind: 'account' }} page={page} articles={null} />
    </SettingsLayout>
  );
}

/** The project's header; "Back to editor" is offered for the article the pages are kept to, unless the project is known not to have it. */
function ProjectFrame({ projectId, name, articles, children }: { projectId: string; name: string; articles: ProjectArticles; children: ReactNode }) {
  const kept = useKeptArticle({ kind: 'project', projectId });
  const articleId = kept !== null && articles?.data?.some((article) => article.id === kept) === false ? null : kept;
  return (
    <PageLayout
      project={{ id: projectId, name }}
      actions={
        articleId === null ? (
          <Button href={buildPath('/projects/:projectId', { projectId })} variant="outline">
            Back to the project
          </Button>
        ) : (
          <Button href={buildPath('/projects/:projectId/articles/:articleId/editor', { projectId, articleId })} variant="outline">
            Back to editor
          </Button>
        )
      }
    >
      {children}
    </PageLayout>
  );
}

/** The model calls of one project, under the project's own header. */
export function ProjectModelCalls({ projectId, page }: { projectId: string; page: ModelCallsPage }) {
  // Reading the project is how its name is learned, and how an unknown project is told from a known one.
  const opened = useResource(() => getProject(projectId), [projectId]);
  const articles = useProjectArticles(projectId);

  if (opened.errorStatus === 404) return <NotFoundScreen />;
  if (opened.data === null) {
    return <PendingPage opening="Opening the model calls" failure="The model calls could not be opened." error={opened.error} onRetry={opened.reload} />;
  }

  const project = opened.data;
  return (
    <ProjectFrame projectId={project.id} name={project.title} articles={articles}>
      <Page scope={{ kind: 'project', projectId: project.id }} page={page} articles={articles} />
    </ProjectFrame>
  );
}
