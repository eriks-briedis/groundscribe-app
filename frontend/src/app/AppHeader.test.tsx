import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { stubWindowWidth } from '@/test/windowWidth';

import { AppHeader, type AppHeaderProps } from './AppHeader';
import { AuthLayout, SettingsLayout, WorkspaceLayout } from './layouts';
import { Router } from './router';
import { ThemeProvider } from './theme';

afterEach(() => {
  vi.unstubAllGlobals();
  window.history.replaceState(null, '', '/');
  localStorage.clear();
  document.documentElement.removeAttribute('data-theme');
});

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

  it('names the project and offers its tabs in the project form', () => {
    render(
      <AppHeader
        user={{ displayName: 'Writer', isAdmin: false }}
        project={{ id: 'p 1', title: 'Notes on a failed retrieval eval' }}
      />,
    );

    expect(screen.getByText('Notes on a failed retrieval eval')).toBeInTheDocument();
    expect(screen.getByRole('navigation', { name: 'Project' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Editor' })).toHaveAttribute('href', '/projects/p%201/editor');
    expect(screen.queryByRole('navigation', { name: 'Main' })).not.toBeInTheDocument();
    expect(screen.getByText('Writer')).toBeInTheDocument();
  });

  it('gives the right-hand side of the project form to the screen', () => {
    render(
      <AppHeader
        project={{ id: 'p1', title: 'Notes' }}
        actions={<span>Autosaved, revision 14</span>}
      />,
    );

    expect(screen.getByText('Autosaved, revision 14')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Settings' })).not.toBeInTheDocument();
  });

  it('lets the screen put a control in place of the project\'s name', () => {
    render(<AppHeader project={{ id: 'p1', title: <button type="button">Rename Notes</button> }} />);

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
      <WorkspaceLayout project={{ id: 'p1', title: 'Notes' }} actions={<span>Saved</span>} rail={<p>No sources yet.</p>}>
        <p>The article</p>
      </WorkspaceLayout>,
    );

    expect(screen.getByRole('banner')).toHaveTextContent('Saved');
    expect(screen.getByRole('complementary')).toHaveTextContent('No sources yet.');
    expect(screen.getByRole('main')).toHaveTextContent('The article');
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

const PROJECT = { id: 'p1', title: 'Notes on a failed retrieval eval' };
const WRITER = { displayName: 'Writer', isAdmin: false };
const more = () => screen.getByRole('button', { name: 'More' });
const itemsOf = () => [...document.querySelectorAll('[role^="menuitem"]')].map((item) => item.textContent);

describe('AppHeader on a phone', () => {
  it('is one row: the logo mark alone, the project, what the screen keeps beside the menu, and one More button', () => {
    stubWindowWidth(390);
    render(<AppHeader user={WRITER} project={PROJECT} compact={<span>Saved</span>} />);

    expect(screen.getByRole('link', { name: 'GroundScribe, all projects' })).toHaveAttribute('href', '/projects');
    expect(screen.queryByText('GroundScribe')).not.toBeInTheDocument();
    expect(screen.getByText('Notes on a failed retrieval eval')).toBeInTheDocument();
    expect(screen.getByText('Saved')).toBeInTheDocument();
    expect(screen.queryByRole('navigation')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /theme/ })).not.toBeInTheDocument();
    expect(screen.getAllByRole('button')).toEqual([more()]);
  });

  it('holds the project\'s places, what the screen adds, Settings and the theme choice, and marks where the person is', async () => {
    stubWindowWidth(390);
    showAt('/projects/p1/editor', { user: WRITER, project: PROJECT, menuItems: [{ id: 'comments', label: 'Comments · 2', onSelect: () => undefined }] });

    await userEvent.click(more());

    expect(itemsOf()).toEqual(['Sources', 'Editor', 'Draft', 'Versions', 'Export', 'Model calls', 'Comments · 2', 'Settings', 'System theme', 'Light theme', 'Dark theme']);
    expect(screen.getByRole('menuitem', { name: 'Editor' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('menuitem', { name: 'Sources' })).not.toHaveAttribute('aria-current');
    expect(screen.getByRole('menuitemradio', { name: 'System theme' })).toHaveAttribute('aria-checked', 'true');
  });

  it('goes to a place through the screen\'s own way of leaving, and gives the focus back to the button', async () => {
    stubWindowWidth(390);
    const goTo = vi.fn();
    render(<AppHeader user={WRITER} project={PROJECT} goTo={goTo} />);

    await userEvent.click(more());
    await userEvent.click(screen.getByRole('menuitem', { name: 'Versions' }));

    expect(goTo).toHaveBeenCalledWith('/projects/p1/versions');
    expect(more()).toHaveFocus();
  });

  it('changes the theme from the menu', async () => {
    stubWindowWidth(390);
    showAt('/projects/p1/editor', { user: WRITER, project: PROJECT });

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

  it('lets the project\'s name be a control that renames it', () => {
    stubWindowWidth(390);
    render(<AppHeader project={{ id: 'p1', title: <button type="button">Rename Notes</button> }} />);

    expect(screen.getByRole('button', { name: 'Rename Notes' })).toBeInTheDocument();
  });
});

describe('AppHeader on a tablet', () => {
  it('keeps the tabs and the name in the row, and puts the rest in the menu without Sources and Editor twice', async () => {
    stubWindowWidth(900);
    render(<AppHeader user={WRITER} project={PROJECT} compact={<span>Saved</span>} />);

    expect(screen.getByRole('navigation', { name: 'Project' })).toHaveTextContent('SourcesEditor');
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
    render(<AppHeader user={WRITER} project={PROJECT} actions={<span>Autosaved</span>} compact={<span>Compact</span>} />);

    expect(screen.getByText('GroundScribe')).toBeInTheDocument();
    expect(screen.getByText('Autosaved')).toBeInTheDocument();
    expect(screen.queryByText('Compact')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'More' })).not.toBeInTheDocument();
  });
});
