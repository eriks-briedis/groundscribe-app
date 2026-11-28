import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useEffect, useState } from 'react';
import { beforeEach, describe, expect, it } from 'vitest';

import {
  Link,
  PageTitle,
  Router,
  buildPath,
  isCurrentPath,
  matchPath,
  matchRoute,
  navigate,
  usePageTitle,
  useRoute,
  type Route,
} from './router';

function Where() {
  const route = useRoute();
  return (
    <p data-testid="where">
      {route.name ?? 'none'}|{route.pattern ?? 'none'}|{JSON.stringify(route.params)}|{route.search}
    </p>
  );
}

const routes: Route[] = [
  { path: '/', redirectTo: '/projects' },
  {
    path: '/projects',
    name: 'projects',
    title: 'Projects',
    render: () => (
      <>
        <h1>Projects</h1>
        <Link to="/projects/p%201/editor">Open</Link>
        <Where />
      </>
    ),
  },
  {
    path: '/projects/:projectId/editor',
    name: 'editor',
    title: 'Editor',
    render: ({ projectId }) => (
      <>
        <h1>Editor for {projectId}</h1>
        <Where />
      </>
    ),
  },
  { path: '/setup/:token', name: 'setup-token', title: 'Setup', render: ({ token }) => <h1>Setup {token}</h1> },
];

function mount(at: string) {
  window.history.replaceState(null, '', at);
  return render(<Router routes={routes} notFound={<h1>Not found</h1>} />);
}

beforeEach(() => {
  window.history.replaceState(null, '', '/');
});

describe('matchPath', () => {
  it('matches literal segments and ignores a trailing slash', () => {
    expect(matchPath('/projects', '/projects')).toEqual({});
    expect(matchPath('/projects', '/projects/')).toEqual({});
    expect(matchPath('/projects', '/project')).toBeNull();
  });

  it('reads and decodes parameters', () => {
    expect(matchPath('/projects/:projectId/editor', '/projects/a%20b/editor')).toEqual({
      projectId: 'a b',
    });
  });

  it('matches whole paths only', () => {
    expect(matchPath('/projects/:projectId', '/projects/1/editor')).toBeNull();
    expect(matchPath('/setup/:token', '/setup')).toBeNull();
  });

  it('treats a malformed escape as no match', () => {
    expect(matchPath('/setup/:token', '/setup/%E0%A4%A')).toBeNull();
  });
});

describe('matchRoute and buildPath', () => {
  it('returns the first matching route with its parameters', () => {
    const match = matchRoute(routes, '/setup/abc');
    expect(match?.route.path).toBe('/setup/:token');
    expect(match?.params).toEqual({ token: 'abc' });
    expect(matchRoute(routes, '/nowhere')).toBeNull();
  });

  it('builds a path from a pattern', () => {
    expect(buildPath('/projects/:projectId/editor', { projectId: 'a b' })).toBe(
      '/projects/a%20b/editor',
    );
    expect(() => buildPath('/projects/:projectId')).toThrow(/projectId/);
  });
});

describe('isCurrentPath', () => {
  it('matches by prefix unless asked to be exact', () => {
    expect(isCurrentPath('/settings/password', '/settings')).toBe(true);
    expect(isCurrentPath('/settings/password', '/settings', true)).toBe(false);
    expect(isCurrentPath('/settingsx', '/settings')).toBe(false);
    expect(isCurrentPath('/projects', '/projects/1')).toBe(false);
  });
});

describe('Router', () => {
  it('renders the screen for the address, with its parameters', () => {
    mount('/projects/42/editor?tab=evidence');

    expect(screen.getByRole('heading', { name: 'Editor for 42' })).toBeInTheDocument();
    expect(screen.getByTestId('where')).toHaveTextContent(
      'editor|/projects/:projectId/editor|{"projectId":"42"}|?tab=evidence',
    );
  });

  it('redirects without leaving the old address in history', async () => {
    const before = window.history.length;
    mount('/');

    expect(await screen.findByRole('heading', { name: 'Projects' })).toBeInTheDocument();
    expect(window.location.pathname).toBe('/projects');
    expect(window.history.length).toBe(before);
  });

  it('falls back to the not-found screen', () => {
    mount('/no/such/place');

    expect(screen.getByRole('heading', { name: 'Not found' })).toBeInTheDocument();
  });

  it('follows navigate()', () => {
    mount('/projects');

    act(() => navigate('/setup/tok'));

    expect(screen.getByRole('heading', { name: 'Setup tok' })).toBeInTheDocument();
    expect(window.location.pathname).toBe('/setup/tok');
  });

  it('follows the back button', async () => {
    mount('/projects');
    act(() => navigate('/setup/tok'));

    act(() => {
      window.history.replaceState(null, '', '/projects');
      window.dispatchEvent(new PopStateEvent('popstate'));
    });

    expect(screen.getByRole('heading', { name: 'Projects' })).toBeInTheDocument();
  });
});

describe('focus after navigation', () => {
  function Late() {
    const [ready, setReady] = useState(false);
    useEffect(() => {
      const timer = setTimeout(() => setReady(true), 10);
      return () => clearTimeout(timer);
    }, []);
    return ready ? (
      <main>
        <h1>Loaded late</h1>
      </main>
    ) : (
      <p>Loading</p>
    );
  }

  it('does not take a heading of the article being edited for the heading of the screen', () => {
    const article = (
      <main>
        <div contentEditable suppressContentEditableWarning>
          <h1>The title of the article</h1>
        </div>
      </main>
    );
    window.history.replaceState(null, '', '/projects');
    render(<Router routes={[...routes, { path: '/write', name: 'write', title: 'Write', render: () => article }]} notFound={null} />);

    act(() => navigate('/write'));

    expect(screen.getByRole('main')).toHaveFocus();
  });

  it('waits for a screen that is still loading, then focuses its heading', async () => {
    window.history.replaceState(null, '', '/projects');
    render(
      <Router
        routes={[...routes, { path: '/late', name: 'late', title: 'Late', render: () => <Late /> }]}
        notFound={<h1>Not found</h1>}
      />,
    );

    act(() => navigate('/late'));

    expect(await screen.findByRole('heading', { name: 'Loaded late' })).toHaveFocus();
  });
});

describe('Link', () => {
  it('is a real anchor that navigates in place on a plain click', async () => {
    mount('/projects');
    const link = screen.getByRole('link', { name: 'Open' });

    expect(link).toHaveAttribute('href', '/projects/p%201/editor');
    await userEvent.click(link);

    expect(screen.getByRole('heading', { name: 'Editor for p 1' })).toBeInTheDocument();
  });

  it('leaves a modified click to the browser', async () => {
    mount('/projects');
    const link = screen.getByRole('link', { name: 'Open' });
    link.addEventListener('click', (event) => event.preventDefault());

    const user = userEvent.setup();
    await user.keyboard('{Control>}');
    await user.click(link);
    await user.keyboard('{/Control}');

    expect(window.location.pathname).toBe('/projects');
  });
});

describe('usePageTitle', () => {
  /** What the guard does for every screen: names it after its route. */
  function Screen({ title }: { title: string | null }) {
    usePageTitle(title);
    return (
      <>
        <PageTitle title={useRoute().title} />
        <h1>Article</h1>
      </>
    );
  }

  const article = (title: string | null): Route[] => [
    { path: '/article', name: 'article', title: 'Editor', render: () => <Screen title={title} /> },
    { path: '/elsewhere', name: 'elsewhere', title: 'Elsewhere', render: () => <PageTitle title="Elsewhere" /> },
  ];

  it('replaces the title of the route while the screen is mounted', () => {
    window.history.replaceState(null, '', '/article');
    render(<Router routes={article('Notes on a failed retrieval eval')} notFound={null} />);

    expect(document.title).toBe('Notes on a failed retrieval eval · GroundScribe');
  });

  it('follows the title as it changes', () => {
    window.history.replaceState(null, '', '/article');
    const { rerender } = render(<Router routes={article('First')} notFound={null} />);

    rerender(<Router routes={article('Second')} notFound={null} />);

    expect(document.title).toBe('Second · GroundScribe');
  });

  it('gives the title of the route back for null', () => {
    window.history.replaceState(null, '', '/article');
    const { rerender } = render(<Router routes={article('First')} notFound={null} />);

    rerender(<Router routes={article(null)} notFound={null} />);

    expect(document.title).toBe('Editor · GroundScribe');
  });

  it('is gone with the screen: the next screen names itself', () => {
    window.history.replaceState(null, '', '/article');
    render(<Router routes={article('First')} notFound={null} />);

    act(() => navigate('/elsewhere'));

    expect(document.title).toBe('Elsewhere · GroundScribe');
  });
});
