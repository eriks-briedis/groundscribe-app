import type { ReactNode } from 'react';

import { openDocument } from '@/api/projects';
import type { TraceScope } from '@/api/traces';
import { PageLayout, SettingsLayout } from '@/app/layouts';
import { NotFoundScreen } from '@/app/NotFound';
import { useResource } from '@/app/resource';
import { buildPath, useRoute } from '@/app/router';
import { Button } from '@/ui/Button';

import { PendingPage } from '../shared/PendingPage';

import { CallView } from './CallView';
import { OperationView } from './OperationView';
import { jobInSearch } from './places';
import { TraceListView } from './TraceListView';

import '../shared/screen.css';
import './modelCalls.css';

/** Which of the three pages is shown. */
export type ModelCallsPage = { name: 'list' } | { name: 'operation'; operationId: string } | { name: 'call'; operationId: string; callId: string };

function Page({ scope, page }: { scope: TraceScope; page: ModelCallsPage }) {
  const { search } = useRoute();
  if (page.name === 'operation') return <OperationView scope={scope} operationId={page.operationId} />;
  if (page.name === 'call') return <CallView scope={scope} operationId={page.operationId} callId={page.callId} />;
  return <TraceListView scope={scope} jobId={jobInSearch(search)} />;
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
      <Page scope={{ kind: 'account' }} page={page} />
    </SettingsLayout>
  );
}

function ProjectFrame({ projectId, title, children }: { projectId: string; title: string; children: ReactNode }) {
  return (
    <PageLayout
      project={{ id: projectId, title }}
      actions={
        <Button href={buildPath('/projects/:projectId/editor', { projectId })} variant="outline">
          Back to editor
        </Button>
      }
    >
      {children}
    </PageLayout>
  );
}

/** The model calls of one project, under the project's own header. */
export function ProjectModelCalls({ projectId, page }: { projectId: string; page: ModelCallsPage }) {
  // Opening the article is how the project's title is learned, and how an unknown project is told from a known one.
  const opened = useResource(() => openDocument(projectId), [projectId]);

  if (opened.errorStatus === 404) return <NotFoundScreen />;
  if (opened.data === null) {
    return <PendingPage opening="Opening the model calls" failure="The model calls could not be opened." error={opened.error} onRetry={opened.reload} />;
  }

  const { project } = opened.data;
  return (
    <ProjectFrame projectId={project.id} title={project.title}>
      <Page scope={{ kind: 'project', projectId: project.id }} page={page} />
    </ProjectFrame>
  );
}
