import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { describe, expect, it } from 'vitest';

import { Router } from '@/app/router';

import { NavTabs, Tabs } from './Tabs';

function SidePanel() {
  const [tab, setTab] = useState<'evidence' | 'comments'>('evidence');
  return (
    <Tabs
      label="Side panel"
      value={tab}
      onChange={setTab}
      tabs={[
        { id: 'evidence', label: 'Evidence', panel: <p>Selected claim</p> },
        { id: 'comments', label: 'Comments · 3', panel: <p>Pending</p> },
      ]}
    />
  );
}

describe('Tabs', () => {
  it('shows the selected tab and its panel only', () => {
    render(<SidePanel />);

    expect(screen.getByRole('tablist', { name: 'Side panel' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Evidence' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tabpanel', { name: 'Evidence' })).toHaveTextContent('Selected claim');
    expect(screen.queryByText('Pending')).not.toBeInTheDocument();
  });

  it('switches on click', async () => {
    render(<SidePanel />);

    await userEvent.click(screen.getByRole('tab', { name: 'Comments · 3' }));

    expect(screen.getByRole('tabpanel', { name: 'Comments · 3' })).toHaveTextContent('Pending');
  });

  it('moves with the arrow keys and keeps one tab stop', async () => {
    render(<SidePanel />);
    const evidence = screen.getByRole('tab', { name: 'Evidence' });
    const comments = screen.getByRole('tab', { name: 'Comments · 3' });

    await userEvent.tab();
    expect(evidence).toHaveFocus();
    expect(comments).toHaveAttribute('tabindex', '-1');

    await userEvent.keyboard('{ArrowRight}');
    expect(comments).toHaveFocus();
    expect(comments).toHaveAttribute('aria-selected', 'true');

    await userEvent.keyboard('{ArrowRight}');
    expect(evidence).toHaveFocus();
  });
});

describe('NavTabs', () => {
  function mount(at: string) {
    window.history.replaceState(null, '', at);
    const nav = (
      <NavTabs
        label="Settings"
        variant="menu"
        items={[
          { to: '/settings/model', label: 'Model connection' },
          { to: '/settings/password', label: 'Password' },
        ]}
      />
    );
    return render(
      <Router
        routes={[
          { path: '/settings/model', name: 'model', title: 'Model', render: () => nav },
          { path: '/settings/password', name: 'password', title: 'Password', render: () => nav },
        ]}
        notFound={null}
      />,
    );
  }

  it('is a named navigation of links, with the current page marked', () => {
    mount('/settings/password');

    expect(screen.getByRole('navigation', { name: 'Settings' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Password' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('link', { name: 'Model connection' })).not.toHaveAttribute('aria-current');
  });

  it('marks an item that asks for the exact path only on that path', () => {
    window.history.replaceState(null, '', '/settings/password');
    render(
      <Router
        routes={[
          {
            path: '/settings/password',
            name: 'password',
            title: 'Password',
            render: () => (
              <NavTabs
                label="Settings"
                items={[
                  { to: '/settings', label: 'Overview', exact: true },
                  { to: '/settings/password', label: 'Password' },
                ]}
              />
            ),
          },
        ]}
        notFound={null}
      />,
    );

    expect(screen.getByRole('link', { name: 'Overview' })).not.toHaveAttribute('aria-current');
    expect(screen.getByRole('link', { name: 'Password' })).toHaveAttribute('aria-current', 'page');
  });

  it('navigates without a page load', async () => {
    mount('/settings/password');

    await userEvent.click(screen.getByRole('link', { name: 'Model connection' }));

    expect(window.location.pathname).toBe('/settings/model');
    expect(screen.getByRole('link', { name: 'Model connection' })).toHaveAttribute(
      'aria-current',
      'page',
    );
  });
});
