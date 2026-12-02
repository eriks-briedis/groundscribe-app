/**
 * The route table.
 *
 * Every screen is registered here, with who may open it, so this file is the
 * map of the application. The development pages are not guarded: they need no
 * backend.
 */
import { Suspense, lazy, type ReactNode } from 'react';

import { OpenLatestArticle } from '@/screens/articles/OpenLatestArticle';
import { ProjectScreen } from '@/screens/articles/ProjectScreen';
import { SetupLinkScreen } from '@/screens/auth/SetupLinkScreen';
import { SetupScreen } from '@/screens/auth/SetupScreen';
import { SignInScreen } from '@/screens/auth/SignInScreen';
import { DraftScreen } from '@/screens/draft/DraftScreen';
import { EditorScreen } from '@/screens/editor/EditorScreen';
import { OpenLastArticle } from '@/screens/editor/OpenLastArticle';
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
import { PageTitle, type Route, type RouteParams } from './router';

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

const OLD_ARTICLE_SCREENS = [
  { screen: 'editor', title: 'Editor' },
  { screen: 'versions', title: 'Version history' },
  { screen: 'export', title: 'Export' },
  { screen: 'draft', title: 'Draft' },
] as const;

export const routes: readonly Route[] = [
  { path: '/', name: 'start', title: 'Projects', render: () => guarded('user', <OpenLastArticle />) },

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
    path: '/projects/:projectId',
    name: 'project',
    title: 'Project',
    render: ({ projectId }) => guarded('user', <ProjectScreen key={projectId} projectId={projectId ?? ''} />),
  },
  {
    path: '/projects/:projectId/sources',
    name: 'sources',
    title: 'Sources',
    render: ({ projectId }) => guarded('user', <SourcesScreen key={projectId} projectId={projectId ?? ''} />),
  },
  {
    path: '/projects/:projectId/articles/:articleId/draft',
    name: 'draft',
    title: 'Draft',
    render: ({ projectId, articleId }) => guarded('user', <DraftScreen key={articleId} projectId={projectId ?? ''} articleId={articleId ?? ''} />),
  },
  {
    path: '/projects/:projectId/articles/:articleId/editor',
    name: 'editor',
    title: 'Editor',
    render: ({ projectId, articleId }) => guarded('user', <EditorScreen key={articleId} projectId={projectId ?? ''} articleId={articleId ?? ''} />),
  },
  {
    path: '/projects/:projectId/articles/:articleId/versions',
    name: 'versions',
    title: 'Version history',
    render: ({ projectId, articleId }) => guarded('user', <VersionsScreen key={articleId} projectId={projectId ?? ''} articleId={articleId ?? ''} />),
  },
  {
    path: '/projects/:projectId/articles/:articleId/export',
    name: 'export',
    title: 'Export',
    render: ({ projectId, articleId }) => guarded('user', <ExportScreen key={articleId} projectId={projectId ?? ''} articleId={articleId ?? ''} />),
  },
  // Addresses from before a project held several articles: they lead to the same screen of the article saved last.
  ...OLD_ARTICLE_SCREENS.map(({ screen, title }) => ({
    path: `/projects/:projectId/${screen}`,
    name: `${screen}-of-latest`,
    title,
    render: ({ projectId }: RouteParams) => guarded('user', <OpenLatestArticle key={projectId} projectId={projectId ?? ''} screen={screen} />),
  })),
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
