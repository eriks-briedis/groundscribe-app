import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { IssuedLink } from '@/api/admin';

import { IssuedLinkPanel } from './IssuedLinkPanel';

afterEach(() => vi.unstubAllGlobals());

const issued: IssuedLink = {
  user: { id: 'u-1', display_name: 'Writer', login: 'writer', role: 'user', status: 'pending', created_at: '2026-03-01T10:00:00Z' },
  setup_token: 'a-token',
  purpose: 'setup',
  expires_at: '2026-03-04T10:00:00Z',
};

async function copyWithoutClipboard(platform: string) {
  vi.stubGlobal('navigator', { platform, clipboard: { writeText: () => Promise.reject(new Error('denied')) } });
  render(<IssuedLinkPanel issued={issued} />);
  await userEvent.click(screen.getByRole('button', { name: 'Copy link' }));
}

describe('IssuedLinkPanel', () => {
  it('asks for Ctrl+C when the link could not be copied', async () => {
    await copyWithoutClipboard('Linux x86_64');

    expect(await screen.findByText('Could not copy. The link is selected: press Ctrl+C.')).toBeInTheDocument();
  });

  it('asks for ⌘C on an Apple platform', async () => {
    await copyWithoutClipboard('MacIntel');

    expect(await screen.findByText('Could not copy. The link is selected: press ⌘C.')).toBeInTheDocument();
  });
});
