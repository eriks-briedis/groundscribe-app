/**
 * The route table.
 *
 * Every screen is registered here, with who may open it, so this file is the
 * map of the application. The development pages are not guarded: they need no
 * backend.
 */
import { Suspense, lazy, type ReactNode } from 'react';

import { SetupLinkScreen } from '@/screens/auth/SetupLinkScreen';
import { SetupScreen } from '@/screens/auth/SetupScreen';
import { SignInScreen } from '@/screens/auth/SignInScreen';
import { DraftScreen } from '@/screens/draft/DraftScreen';
import { EditorScreen } from '@/screens/editor/EditorScreen';
import { OpenLastProject } from '@/screens/editor/OpenLastProject';
import { ExportScreen } from '@/screens/export/ExportScreen';
import { AccountModelCalls, ProjectModelCalls } from '@/screens/modelCalls/ModelCallsScreen';
import { ProjectsScreen } from '@/screens/projects/ProjectsScreen';
import { AccountsScreen } from '@/screens/settings/accounts/AccountsScreen';
import { AccessKeysScreen } from '@/screens/settings/keys/AccessKeysScreen';
import { ModelConnectionScreen } from '@/screens/settings/model/ModelConnectionScreen';
import { PasswordScreen } from '@/screens/settings/PasswordScreen';
import { SessionsScreen } from '@/screens/settings/SessionsScreen';
import { SourcesScreen } from '@/screens/sources/SourcesScreen';
import { VersionsScreen } from '@/screens/versions/VersionsScreen';
import { Spinner } from '@/ui/Spinner';

import { Guard, type Audience } from './guards';
import { NotFoundScreen } from './NotFound';
import { PageTitle, type Route } from './router';

/** Wrap a screen in the guard that decides who may see it. */
function guarded(audience: Audience, screen: ReactNode): ReactNode {
  return <Guard audience={audience}>{screen}</Guard>;
}

/** An unknown address. Signed out, it leads to sign-in like any other, so it reveals nothing. */
export function NotFound() {
  return guarded('user', <NotFoundScreen />);
}

// Behind the build-time flag so the development pages and their chunks stay out of production.
const UiGallery = import.meta.env.DEV ? lazy(() => import('@/dev/UiGallery')) : null;
const EditorPlayground = import.meta.env.DEV ? lazy(() => import('@/dev/EditorPlayground')) : null;

function devScreen(path: string, name: string, title: string, Screen: ReturnType<typeof lazy> | null): Route[] {
  if (!Screen) return [];
  return [
    {
      path,
      name,
      title,
      render: () => (
        <Suspense fallback={<Spinner showLabel />}>
          <PageTitle title={title} />
          <Screen />
        </Suspense>
      ),
    },
  ];
}

const devRoutes: Route[] = [
  ...devScreen('/_ui', 'ui-gallery', 'UI gallery', UiGallery),
  ...devScreen('/_editor', 'editor-playground', 'Editor playground', EditorPlayground),
];

export const routes: readonly Route[] = [
  { path: '/', name: 'start', title: 'Projects', render: () => guarded('user', <OpenLastProject />) },

  { path: '/setup', name: 'first-run-setup', title: 'Set up GroundScribe', render: () => guarded('first-run', <SetupScreen />) },
  {
    path: '/setup/:token',
    name: 'account-setup',
    title: 'Set your password',
    render: ({ token }) => guarded('anyone', <SetupLinkScreen token={token ?? ''} />),
  },
  { path: '/sign-in', name: 'sign-in', title: 'Sign in', render: () => guarded('guest', <SignInScreen />) },

  { path: '/projects', name: 'projects', title: 'Projects', render: () => guarded('user', <ProjectsScreen />) },
  {
    path: '/projects/:projectId/sources',
    name: 'sources',
    title: 'Sources',
    render: ({ projectId }) => guarded('user', <SourcesScreen key={projectId} projectId={projectId ?? ''} />),
  },
  {
    path: '/projects/:projectId/draft',
    name: 'draft',
    title: 'Draft',
    render: ({ projectId }) => guarded('user', <DraftScreen key={projectId} projectId={projectId ?? ''} />),
  },
  {
    path: '/projects/:projectId/editor',
    name: 'editor',
    title: 'Editor',
    render: ({ projectId }) => guarded('user', <EditorScreen key={projectId} projectId={projectId ?? ''} />),
  },
  {
    path: '/projects/:projectId/versions',
    name: 'versions',
    title: 'Version history',
    render: ({ projectId }) => guarded('user', <VersionsScreen key={projectId} projectId={projectId ?? ''} />),
  },
  {
    path: '/projects/:projectId/export',
    name: 'export',
    title: 'Export',
    render: ({ projectId }) => guarded('user', <ExportScreen key={projectId} projectId={projectId ?? ''} />),
  },
  {
    path: '/projects/:projectId/model-calls',
    name: 'model-calls',
    title: 'Model calls',
    render: ({ projectId }) => guarded('user', <ProjectModelCalls key={projectId} projectId={projectId ?? ''} page={{ name: 'list' }} />),
  },
  {
    path: '/projects/:projectId/model-calls/:operationId',
    name: 'model-calls-operation',
    title: 'Model calls',
    render: ({ projectId, operationId }) =>
      guarded('user', <ProjectModelCalls key={projectId} projectId={projectId ?? ''} page={{ name: 'operation', operationId: operationId ?? '' }} />),
  },
  {
    path: '/projects/:projectId/model-calls/:operationId/calls/:callId',
    name: 'model-calls-call',
    title: 'Model calls',
    render: ({ projectId, operationId, callId }) =>
      guarded('user', <ProjectModelCalls key={projectId} projectId={projectId ?? ''} page={{ name: 'call', operationId: operationId ?? '', callId: callId ?? '' }} />),
  },

  { path: '/settings/model', name: 'model-connection', title: 'Model connection', render: () => guarded('user', <ModelConnectionScreen />) },
  { path: '/settings/password', name: 'password', title: 'Password', render: () => guarded('user', <PasswordScreen />) },
  { path: '/settings/sessions', name: 'sessions', title: 'Active sessions', render: () => guarded('user', <SessionsScreen />) },
  { path: '/settings/access-keys', name: 'access-keys', title: 'Access keys', render: () => guarded('user', <AccessKeysScreen />) },
  { path: '/settings/model-calls', name: 'settings-model-calls', title: 'Model calls', render: () => guarded('user', <AccountModelCalls page={{ name: 'list' }} />) },
  {
    path: '/settings/model-calls/:operationId',
    name: 'settings-model-calls-operation',
    title: 'Model calls',
    render: ({ operationId }) => guarded('user', <AccountModelCalls page={{ name: 'operation', operationId: operationId ?? '' }} />),
  },
  {
    path: '/settings/model-calls/:operationId/calls/:callId',
    name: 'settings-model-calls-call',
    title: 'Model calls',
    render: ({ operationId, callId }) =>
      guarded('user', <AccountModelCalls page={{ name: 'call', operationId: operationId ?? '', callId: callId ?? '' }} />),
  },
  { path: '/settings/accounts', name: 'accounts', title: 'Accounts', render: () => guarded('admin', <AccountsScreen />) },

  ...devRoutes,
];
