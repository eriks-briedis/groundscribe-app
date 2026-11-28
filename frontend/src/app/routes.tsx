/**
 * The route table.
 *
 * Every screen is registered here, so this file is the map of the application.
 * Screens that are not built yet show a placeholder inside their real frame.
 */
import { Suspense, lazy } from 'react';

import { Button } from '@/ui/Button';
import { EmptyState } from '@/ui/EmptyState';
import { Spinner } from '@/ui/Spinner';

import { AuthLayout, PageLayout, SettingsLayout } from './layouts';
import type { Route, RouteParams } from './router';

function Placeholder({ screen }: { screen: string }) {
  return <EmptyState title={screen} description="This screen is not built yet." />;
}

function authScreen(screen: string) {
  return (
    <AuthLayout
      heading="Write freely. Inspect the evidence."
      lead="A writing editor for technical articles that keeps each factual claim next to the source passage it came from, and tells you when the supplied material does not support it."
      footer="Source links and checks help you inspect a draft. They are not a guarantee that it is true."
    >
      <Placeholder screen={screen} />
    </AuthLayout>
  );
}

function pageScreen(screen: string) {
  return (
    <PageLayout>
      <Placeholder screen={screen} />
    </PageLayout>
  );
}

function settingsScreen(screen: string) {
  return (
    <SettingsLayout>
      <Placeholder screen={screen} />
    </SettingsLayout>
  );
}

function projectScreen(screen: string) {
  return function render({ projectId }: RouteParams) {
    return (
      <PageLayout project={{ id: projectId ?? '', title: 'Untitled project' }}>
        <Placeholder screen={screen} />
      </PageLayout>
    );
  };
}

export function NotFound() {
  return (
    <PageLayout>
      <EmptyState
        title="Page not found"
        description="Nothing lives at this address."
        action={
          <Button href="/projects" variant="outline">
            Go to Projects
          </Button>
        }
      />
    </PageLayout>
  );
}

// Behind the build-time flag so the gallery and its chunk stay out of production.
const UiGallery = import.meta.env.DEV ? lazy(() => import('@/dev/UiGallery')) : null;

const devRoutes: Route[] = UiGallery
  ? [
      {
        path: '/_ui',
        name: 'ui-gallery',
        render: () => (
          <Suspense fallback={<Spinner showLabel />}>
            <UiGallery />
          </Suspense>
        ),
      },
    ]
  : [];

export const routes: readonly Route[] = [
  { path: '/', redirectTo: '/projects' },

  { path: '/setup', name: 'first-run-setup', render: () => authScreen('First-run setup') },
  { path: '/setup/:token', name: 'account-setup', render: () => authScreen('Account setup') },
  { path: '/sign-in', name: 'sign-in', render: () => authScreen('Sign in') },

  { path: '/projects', name: 'projects', render: () => pageScreen('Projects') },
  { path: '/projects/:projectId/sources', name: 'sources', render: projectScreen('Sources') },
  { path: '/projects/:projectId/brief', name: 'brief', render: projectScreen('Draft brief') },
  { path: '/projects/:projectId/editor', name: 'editor', render: projectScreen('Editor') },
  { path: '/projects/:projectId/versions', name: 'versions', render: projectScreen('Version history') },
  { path: '/projects/:projectId/export', name: 'export', render: projectScreen('Export') },

  { path: '/settings/model', name: 'model-connection', render: () => settingsScreen('Model connection') },
  { path: '/settings/password', name: 'password', render: () => settingsScreen('Password') },
  { path: '/settings/sessions', name: 'sessions', render: () => settingsScreen('Active sessions') },

  { path: '/admin/accounts', name: 'accounts', render: () => pageScreen('Accounts') },

  ...devRoutes,
];
