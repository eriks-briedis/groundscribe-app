import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';

import { claim, claimsState } from '@/test/claims';
import { ARTICLE } from '@/test/projects';
import { source } from '@/test/sources';

import type { ProjectSources } from '../sources/useProjectSources';

import type { ArticleClaimsState } from './claims/useArticleClaims';
import { EditorRail } from './EditorRail';

const sources = { sources: [source({ id: 's-1', name: 'eval-run-notes.md' })], uploads: [], batch: null, loading: false, error: null, add: vi.fn(), reload: vi.fn() } as unknown as ProjectSources;

const CHECKED = '2026-03-01T10:00:00Z';
const PROBLEMS = [
  claim({ id: 'c-1', state: 'contradicted', checked_at: CHECKED }),
  claim({ id: 'c-2', state: 'contradicted', checked_at: CHECKED }),
  claim({ id: 'c-3', state: 'unsupported', checked_at: CHECKED }),
  claim({ id: 'c-4', state: 'needs_rechecking', checked_at: CHECKED }),
  claim({ id: 'c-5', state: 'evidence_linked', checked_at: CHECKED }),
];

function Rail({ state, startFolded = false }: { state: ArticleClaimsState; startFolded?: boolean }) {
  const [collapsed, setCollapsed] = useState(startFolded);
  return <EditorRail article={ARTICLE} claims={state} sources={sources} collapse={{ collapsed, toggle: () => setCollapsed(!collapsed) }} />;
}

describe('the rail, open', () => {
  it('has the claims, the sources and the check, and a button that folds it away', () => {
    render(<Rail state={claimsState(PROBLEMS)} />);

    expect(screen.getByRole('heading', { name: 'Factual claims' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Sources' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Check now' })).toBeInTheDocument();
    const fold = screen.getByRole('button', { name: 'Collapse claims and sources' });
    expect(fold).toHaveAttribute('aria-expanded', 'true');
  });

  it('leads to the model calls of the article', () => {
    render(<Rail state={claimsState(PROBLEMS)} />);

    expect(screen.getByRole('link', { name: 'Model calls' })).toHaveAttribute('href', '/projects/p-1/model-calls?article=a-1');
  });

  it('has no fold button where it is a sheet, which closes instead', () => {
    render(<EditorRail article={ARTICLE} claims={claimsState(PROBLEMS)} sources={sources} />);

    expect(screen.queryByRole('button', { name: /claims and sources/ })).not.toBeInTheDocument();
  });
});

describe('the rail, folded', () => {
  it('shows an expand button and the counts that need attention, and nothing else', () => {
    render(<Rail state={claimsState(PROBLEMS)} startFolded />);

    expect(screen.getByRole('button', { name: 'Expand claims and sources' })).toHaveAttribute('aria-expanded', 'false');
    const list = within(screen.getByRole('region', { name: 'Claims needing attention' }));
    expect(list.getAllByRole('listitem').map((item) => item.textContent)).toEqual(['2' + '2 contradicted', '1' + '1 potentially unsupported', '1' + '1 waiting for a check']);
    expect(screen.queryByRole('heading', { name: 'Factual claims' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Check now' })).not.toBeInTheDocument();
  });

  it('counts waiting claims the way the bar and the button do', () => {
    render(<Rail state={claimsState([claim({ id: 'c-1', state: 'unchecked' }), claim({ id: 'c-2', state: 'needs_rechecking' })])} startFolded />);

    expect(screen.getByText('2 waiting for a check')).toBeInTheDocument();
  });

  it('leaves the link to the model calls for when it is open', () => {
    render(<Rail state={claimsState(PROBLEMS)} startFolded />);

    expect(screen.queryByRole('link', { name: 'Model calls' })).not.toBeInTheDocument();
  });

  it('lists only what needs attention, and says so for a screen reader when nothing does', () => {
    render(<Rail state={claimsState([claim({ state: 'evidence_linked' })])} startFolded />);

    expect(screen.queryAllByRole('listitem')).toHaveLength(0);
    expect(screen.getByText('None.')).toHaveClass('visually-hidden');
  });

  it('opens again with the same button, which keeps the focus', async () => {
    render(<Rail state={claimsState(PROBLEMS)} startFolded />);
    screen.getByRole('button', { name: 'Expand claims and sources' }).focus();

    await userEvent.keyboard('{Enter}');

    const fold = screen.getByRole('button', { name: 'Collapse claims and sources' });
    expect(fold).toHaveFocus();
    expect(screen.getByRole('heading', { name: 'Factual claims' })).toBeInTheDocument();
  });
});
