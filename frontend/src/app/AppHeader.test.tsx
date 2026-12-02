import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { stubWindowWidth } from '@/test/windowWidth';

import { AppHeader, type AppHeaderProps, type HeaderArticle, type HeaderProject } from './AppHeader';
import { AuthLayout, SettingsLayout, WorkspaceLayout } from './layouts';
import { Router } from './router';
import { ThemeProvider } from './theme';

afterEach(() => {
  vi.unstubAllGlobals();
  window.history.replaceState(null, '', '/');
  localStorage.clear();
  document.documentElement.removeAttribute('data-theme');
});

const PROJECT: HeaderProject = { id: 'p1', name: 'Retrieval evaluation' };
const ARTICLE_SWITCH = [
  { id: 'a1', label: 'Notes on a failed retrieval eval', group: 'articles', current: true, onSelect: vi.fn() },
  { id: 'a2', label: 'Chunk overlap', group: 'articles', onSelect: vi.fn() },
  { id: 'new-article', label: 'New article', group: 'new', onSelect: vi.fn() },
];
const NOTES: HeaderArticle = { id: 'a1', title: 'Notes on a failed retrieval eval', switch: ARTICLE_SWITCH, problem: null };
const ARTICLE: HeaderProject = { ...PROJECT, article: NOTES };
const WRITER = { displayName: 'Writer', isAdmin: false };
const more = () => screen.getByRole('button', { name: 'More' });
const itemsOf = () => [...document.querySelectorAll('[role^="menuitem"]')].map((item) => item.textContent);

describe('AppHeader', () => {
  it('shows the brand, the main navigation, the person and a way out', async () => {
    const onSignOut = vi.fn();
    render(<AppHeader user={{ displayName: 'Writer', isAdmin: false }} onSignOut={onSignOut} />);

    expect(screen.getByText('GroundScribe')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Projects' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Settings' })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Accounts' })).not.toBeInTheDocument();
    expect(screen.getByText('Writer')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Sign out' }));
    expect(onSignOut).toHaveBeenCalledTimes(1);
  });

  it('adds the role, but no Accounts item, for an administrator', () => {
    render(<AppHeader user={{ displayName: 'Admin', isAdmin: true }} onSignOut={() => undefined} />);

    expect(screen.getByText('Admin · Administrator')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Accounts' })).not.toBeInTheDocument();
  });

  it('shows nothing about a person when nobody is signed in', () => {
    render(<AppHeader />);

    expect(screen.queryByRole('button', { name: 'Sign out' })).not.toBeInTheDocument();
  });

  it('names the project, leads to its page and offers its tabs in the project form', () => {
    render(<AppHeader user={WRITER} project={{ id: 'p 1', name: 'Retrieval evaluation' }} />);

    expect(screen.getByRole('link', { name: 'Retrieval evaluation' })).toHaveAttribute('href', '/projects/p%201');
    expect(screen.getByRole('navigation', { name: 'Project' })).toHaveTextContent('ArticlesSources');
    expect(screen.getByRole('link', { name: 'Articles' })).toHaveAttribute('href', '/projects/p%201');
    expect(screen.getByRole('link', { name: 'Sources' })).toHaveAttribute('href', '/projects/p%201/sources');
    expect(screen.queryByRole('link', { name: 'Editor' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Switch article' })).not.toBeInTheDocument();
    expect(screen.queryByRole('navigation', { name: 'Main' })).not.toBeInTheDocument();
    expect(screen.getByText('Writer')).toBeInTheDocument();
  });

  it('names the article after the project and offers its editor on an article\'s screen', () => {
    render(<AppHeader user={WRITER} project={{ ...ARTICLE, id: 'p 1', article: { ...NOTES, id: 'a 1' } }} />);

    expect(screen.getByRole('link', { name: 'Retrieval evaluation' })).toHaveAttribute('href', '/projects/p%201');
    expect(screen.getByText('Notes on a failed retrieval eval')).toBeInTheDocument();
    expect(screen.getByRole('navigation', { name: 'Project' })).toHaveTextContent('ArticlesSourcesEditor');
    expect(screen.getByRole('link', { name: 'Editor' })).toHaveAttribute('href', '/projects/p%201/articles/a%201/editor');
  });

  it('marks Articles as the current tab only on the project\'s own page', () => {
    const { unmount } = showAt('/projects/p1', { project: PROJECT });
    expect(screen.getByRole('link', { name: 'Articles' })).toHaveAttribute('aria-current', 'page');
    unmount();

    showAt('/projects/p1/sources', { project: PROJECT });
    expect(screen.getByRole('link', { name: 'Articles' })).not.toHaveAttribute('aria-current');
    expect(screen.getByRole('link', { name: 'Sources' })).toHaveAttribute('aria-current', 'page');
  });

  it('has no link where the project has no name yet', () => {
    render(<AppHeader project={{ ...ARTICLE, name: '' }} />);

    expect(screen.queryByRole('link', { name: 'Retrieval evaluation' })).not.toBeInTheDocument();
    expect(screen.getByText('Notes on a failed retrieval eval')).toBeInTheDocument();
  });

  it('moves between the articles from a menu that the keyboard reaches', async () => {
    const goTo = vi.fn();
    const switchTo = ARTICLE_SWITCH.map((item) => ({ ...item, onSelect: () => goTo(item.id) }));
    render(<AppHeader project={{ ...ARTICLE, article: { ...NOTES, switch: switchTo } }} />);

    screen.getByRole('button', { name: 'Switch article' }).focus();
    await userEvent.keyboard('{ArrowDown}');

    expect(screen.getByRole('menu', { name: 'Switch article' })).toBeInTheDocument();
    expect(itemsOf()).toEqual(['Notes on a failed retrieval eval', 'Chunk overlap', 'New article']);
    expect(screen.getByRole('menuitem', { name: 'Notes on a failed retrieval eval' })).toHaveAttribute('aria-current', 'page');
    await userEvent.keyboard('{ArrowDown}{Enter}');
    expect(goTo).toHaveBeenCalledWith('a2');
    expect(screen.getByRole('button', { name: 'Switch article' })).toHaveFocus();
  });

  it('gives the right-hand side of the project form to the screen', () => {
    render(
      <AppHeader
        project={{ id: 'p1', name: 'Notes' }}
        actions={<span>Autosaved, revision 14</span>}
      />,
    );

    expect(screen.getByText('Autosaved, revision 14')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Settings' })).not.toBeInTheDocument();
  });

  it('lets the screen put a control in place of the article\'s title', () => {
    render(<AppHeader project={{ ...ARTICLE, article: { ...NOTES, title: <button type="button">Rename Notes</button> } }} />);

    expect(screen.getByRole('button', { name: 'Rename Notes' })).toBeInTheDocument();
  });

  it('always carries the theme control', () => {
    render(<AppHeader />);

    expect(screen.getByRole('button', { name: /^Switch to the (light|dark) theme$/ })).toBeInTheDocument();
  });
});

describe('SettingsLayout', () => {
  it('puts the settings menu beside the page', () => {
    render(
      <SettingsLayout aside={<p>What gets sent</p>}>
        <h1>Password</h1>
      </SettingsLayout>,
    );

    const menu = screen.getByRole('navigation', { name: 'Settings' });
    expect(menu).toHaveTextContent('Model connectionPasswordActive sessionsAccess keysModel calls');
    expect(screen.getByRole('main')).toHaveTextContent('Password');
    expect(screen.getByRole('complementary')).toHaveTextContent('What gets sent');
  });
});

describe('WorkspaceLayout', () => {
  it('sets the rail beside the work, under the project header', () => {
    render(
      <WorkspaceLayout project={{ id: 'p1', name: 'Notes' }} actions={<span>Saved</span>} rail={<p>No sources yet.</p>}>
        <p>The article</p>
      </WorkspaceLayout>,
    );

    expect(screen.getByRole('banner')).toHaveTextContent('Saved');
    expect(screen.getByRole('complementary')).toHaveTextContent('No sources yet.');
    expect(screen.getByRole('main')).toHaveTextContent('The article');
  });

  it('says under the header why another article could not be made', () => {
    render(
      <WorkspaceLayout project={{ ...ARTICLE, article: { ...NOTES, problem: 'The server is busy.' } }} rail={<p>No sources yet.</p>}>
        <p>The article</p>
      </WorkspaceLayout>,
    );

    expect(screen.getByRole('alert')).toHaveTextContent('A new article could not be made.');
    expect(screen.getByRole('alert')).toHaveTextContent('The server is busy.');
  });
});

describe('AuthLayout', () => {
  it('sets the form beside the brand panel', () => {
    render(
      <AuthLayout eyebrow="First run" heading="This server has no accounts yet." lead="Create one.">
        <h1>Create the administrator account</h1>
      </AuthLayout>,
    );

    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Create the administrator account');
    expect(screen.getByText('This server has no accounts yet.')).toBeInTheDocument();
    expect(screen.getByRole('banner')).toHaveTextContent('This server has no accounts yet.');
    expect(screen.getByText('First run')).toBeInTheDocument();
    expect(screen.getByRole('main')).toHaveTextContent('Create the administrator account');
  });
});

/** The header at an address, where the router can say which page it is, and with a theme to choose. */
function showAt(path: string, props: AppHeaderProps) {
  window.history.replaceState(null, '', path);
  return render(
    <ThemeProvider>
      <Router routes={[]} notFound={<AppHeader {...props} />} />
    </ThemeProvider>,
  );
}

describe('AppHeader on a phone', () => {
  it('is one row: the logo mark alone, the names, what the screen keeps beside the menu, and one More button', () => {
    stubWindowWidth(390);
    render(<AppHeader user={WRITER} project={ARTICLE} compact={<span>Saved</span>} />);

    expect(screen.getByRole('link', { name: 'GroundScribe, all projects' })).toHaveAttribute('href', '/projects');
    expect(screen.queryByText('GroundScribe')).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Retrieval evaluation' })).toBeInTheDocument();
    expect(screen.getByText('Notes on a failed retrieval eval')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Switch article' })).not.toBeInTheDocument();
    expect(screen.getByText('Saved')).toBeInTheDocument();
    expect(screen.queryByRole('navigation')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /theme/ })).not.toBeInTheDocument();
    expect(screen.getAllByRole('button')).toEqual([more()]);
  });

  it('holds the article\'s places, the project\'s articles, what the screen adds, Settings and the theme choice, and marks where the person is', async () => {
    stubWindowWidth(390);
    showAt('/projects/p1/articles/a1/editor', { user: WRITER, project: ARTICLE, menuItems: [{ id: 'comments', label: 'Comments · 2', onSelect: () => undefined }] });

    await userEvent.click(more());

    expect(itemsOf()).toEqual([
      'Articles',
      'Sources',
      'Editor',
      'Draft',
      'Versions',
      'Export',
      'Model calls',
      'Notes on a failed retrieval eval',
      'Chunk overlap',
      'New article',
      'Comments · 2',
      'Settings',
      'System theme',
      'Light theme',
      'Dark theme',
    ]);
    expect(screen.getByRole('menuitem', { name: 'Editor' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('menuitem', { name: 'Sources' })).not.toHaveAttribute('aria-current');
    expect(screen.getByRole('menuitem', { name: 'Articles' })).not.toHaveAttribute('aria-current');
    expect(screen.getByRole('menuitemradio', { name: 'System theme' })).toHaveAttribute('aria-checked', 'true');
  });

  it('opens the model calls of the article from the menu', async () => {
    stubWindowWidth(390);
    const goTo = vi.fn();
    render(<AppHeader user={WRITER} project={ARTICLE} goTo={goTo} />);

    await userEvent.click(more());
    await userEvent.click(screen.getByRole('menuitem', { name: 'Model calls' }));

    expect(goTo).toHaveBeenCalledWith('/projects/p1/model-calls?article=a1');
  });

  it('holds the project\'s places on a screen of no article, and the model calls of the whole project', async () => {
    stubWindowWidth(390);
    showAt('/projects/p1', { user: WRITER, project: PROJECT });

    await userEvent.click(more());

    expect(itemsOf()).toEqual(['Articles', 'Sources', 'Model calls', 'Settings', 'System theme', 'Light theme', 'Dark theme']);
    expect(screen.getByRole('menuitem', { name: 'Articles' })).toHaveAttribute('aria-current', 'page');
  });

  it('chooses another article from the menu', async () => {
    stubWindowWidth(390);
    const choose = vi.fn();
    const switchTo = ARTICLE_SWITCH.map((item) => ({ ...item, onSelect: () => choose(item.id) }));
    render(<AppHeader user={WRITER} project={{ ...ARTICLE, article: { ...NOTES, switch: switchTo } }} />);

    await userEvent.click(more());
    await userEvent.click(screen.getByRole('menuitem', { name: 'Chunk overlap' }));

    expect(choose).toHaveBeenCalledWith('a2');
  });

  it('goes by the screen\'s own way of leaving from the project\'s name, its tabs and the logo, and by the router when it has none', async () => {
    const goTo = vi.fn();
    render(<AppHeader user={WRITER} project={ARTICLE} goTo={goTo} />);

    await userEvent.click(screen.getByRole('link', { name: 'Retrieval evaluation' }));
    await userEvent.click(screen.getByRole('link', { name: 'Articles' }));
    await userEvent.click(screen.getByRole('link', { name: 'Sources' }));
    await userEvent.click(screen.getByRole('link', { name: 'GroundScribe' }));

    expect(goTo.mock.calls).toEqual([['/projects/p1'], ['/projects/p1'], ['/projects/p1/sources'], ['/projects']]);
    expect(window.location.pathname).toBe('/');
  });

  it('goes to a place through the screen\'s own way of leaving, and gives the focus back to the button', async () => {
    stubWindowWidth(390);
    const goTo = vi.fn();
    render(<AppHeader user={WRITER} project={ARTICLE} goTo={goTo} />);

    await userEvent.click(more());
    await userEvent.click(screen.getByRole('menuitem', { name: 'Versions' }));

    expect(goTo).toHaveBeenCalledWith('/projects/p1/articles/a1/versions');
    expect(more()).toHaveFocus();
  });

  it('changes the theme from the menu', async () => {
    stubWindowWidth(390);
    showAt('/projects/p1/articles/a1/editor', { user: WRITER, project: ARTICLE });

    await userEvent.click(more());
    await userEvent.click(screen.getByRole('menuitemradio', { name: 'Dark theme' }));
    await userEvent.click(more());

    expect(screen.getByRole('menuitemradio', { name: 'Dark theme' })).toHaveAttribute('aria-checked', 'true');
  });

  it('outside a project holds Projects, Settings, the theme and Sign out', async () => {
    stubWindowWidth(390);
    const onSignOut = vi.fn();
    const { unmount } = showAt('/settings/password', { user: WRITER, onSignOut });
    expect(screen.getByText('GroundScribe')).toBeInTheDocument();

    await userEvent.click(more());
    expect(itemsOf()).toEqual(['Projects', 'Settings', 'System theme', 'Light theme', 'Dark theme', 'Sign out']);
    expect(screen.getByRole('menuitem', { name: 'Settings' })).toHaveAttribute('aria-current', 'page');
    await userEvent.click(screen.getByRole('menuitem', { name: 'Sign out' }));
    expect(onSignOut).toHaveBeenCalledTimes(1);
    unmount();

    showAt('/settings/accounts', { user: { displayName: 'Admin', isAdmin: true }, onSignOut });
    await userEvent.click(more());
    expect(itemsOf()).toEqual(['Projects', 'Settings', 'System theme', 'Light theme', 'Dark theme', 'Sign out']);
    expect(screen.getByRole('menuitem', { name: 'Settings' })).toHaveAttribute('aria-current', 'page');
  });

  it('lets the article\'s title be a control that renames it', () => {
    stubWindowWidth(390);
    render(<AppHeader project={{ ...ARTICLE, article: { ...NOTES, title: <button type="button">Rename Notes</button> } }} />);

    expect(screen.getByRole('button', { name: 'Rename Notes' })).toBeInTheDocument();
  });
});

describe('AppHeader on a tablet', () => {
  it('keeps the tabs, the names and the article menu in the row, and puts the rest in the menu without them twice', async () => {
    stubWindowWidth(900);
    render(<AppHeader user={WRITER} project={ARTICLE} compact={<span>Saved</span>} />);

    expect(screen.getByRole('navigation', { name: 'Project' })).toHaveTextContent('ArticlesSourcesEditor');
    expect(screen.getByRole('button', { name: 'Switch article' })).toBeInTheDocument();
    expect(screen.queryByText('GroundScribe')).not.toBeInTheDocument();
    await userEvent.click(more());
    expect(itemsOf()).toEqual(['Draft', 'Versions', 'Export', 'Model calls', 'Settings', 'System theme', 'Light theme', 'Dark theme']);
  });

  it('keeps the main tabs outside a project', () => {
    stubWindowWidth(900);
    render(<AppHeader user={WRITER} />);

    expect(screen.getByRole('navigation', { name: 'Main' })).toHaveTextContent('ProjectsSettings');
  });
});

describe('AppHeader where there is room', () => {
  it('is the full header on a wide window, with no menu', () => {
    stubWindowWidth(1440);
    render(<AppHeader user={WRITER} project={ARTICLE} actions={<span>Autosaved</span>} compact={<span>Compact</span>} />);

    expect(screen.getByText('GroundScribe')).toBeInTheDocument();
    expect(screen.getByText('Autosaved')).toBeInTheDocument();
    expect(screen.queryByText('Compact')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'More' })).not.toBeInTheDocument();
  });
});
