import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { AppHeader } from './AppHeader';
import { AuthLayout, SettingsLayout, WorkspaceLayout } from './layouts';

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

  it('adds Accounts and the role for an administrator', () => {
    render(<AppHeader user={{ displayName: 'Admin', isAdmin: true }} onSignOut={() => undefined} />);

    expect(screen.getByRole('link', { name: 'Accounts' })).toHaveAttribute('href', '/admin/accounts');
    expect(screen.getByText('Admin · Administrator')).toBeInTheDocument();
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
    expect(menu).toHaveTextContent('Model connectionPasswordActive sessions');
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
