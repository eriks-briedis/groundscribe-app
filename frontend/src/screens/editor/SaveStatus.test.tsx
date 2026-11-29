import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeSaving } from '@/test/claims';
import { stubWindowWidth } from '@/test/windowWidth';

import type { SaveStatus as Status } from './documentSaver';
import { SaveStatus } from './SaveStatus';
import type { DocumentSaving } from './useDocumentSaving';

const WARNING = 'This browser cannot keep a safety copy. Do not close the tab until it says Saved.';

function show(status: Status, backupFailed = false, unapplied?: number) {
  const saving = { status, revision: 5, backupFailed, retryNow: () => undefined } as DocumentSaving;
  render(<SaveStatus saving={saving} unapplied={unapplied} />);
}

describe('SaveStatus', () => {
  it.each([
    ['saved', 'Saved, revision 5'],
    ['unsaved', 'Unsaved changes'],
    ['saving', 'Saving…'],
    ['offline', 'Not saved. Retrying…'],
    ['conflict', 'Not saved: changed elsewhere'],
    ['invalid', 'Not saved'],
    ['signed-out', 'Not saved: you were signed out'],
  ] as const)('says what %s means', (status, text) => {
    show(status);

    expect(document.querySelector('[aria-live="polite"]')).toHaveTextContent(new RegExp(`^${text}$`));
  });

  it.each([
    [1, 'Saved, revision 5 · 1 proposal not yet applied'],
    [2, 'Saved, revision 5 · 2 proposals not yet applied'],
  ])('says how many proposed edits wait for a decision: %s', (unapplied, text) => {
    show('saved', false, unapplied);

    expect(document.querySelector('[aria-live="polite"]')).toHaveTextContent(new RegExp(`^${text}$`));
  });

  it('says nothing of proposed edits when none wait', () => {
    show('saved', false, 0);

    expect(document.querySelector('[aria-live="polite"]')).toHaveTextContent(/^Saved, revision 5$/);
  });

  it.each([
    ['unsaved', 'Unsaved changes'],
    ['saving', 'Saving…'],
  ] as const)('keeps %s from being read out, since typing passes through it every few seconds', (status, text) => {
    show(status);

    expect(screen.getByText(text)).toHaveAttribute('aria-hidden', 'true');
  });

  it.each([
    ['saved', 'Saved, revision 5'],
    ['offline', 'Not saved. Retrying…'],
    ['conflict', 'Not saved: changed elsewhere'],
    ['invalid', 'Not saved'],
    ['signed-out', 'Not saved: you were signed out'],
  ] as const)('lets a screen reader hear where saving ended up and what went wrong: %s', (status, text) => {
    show(status);

    expect(screen.getByText(text)).not.toHaveAttribute('aria-hidden');
    expect(screen.getByText(text).closest('[aria-live="polite"]')).not.toBeNull();
  });

  it.each(['unsaved', 'offline', 'conflict', 'invalid', 'signed-out'] as const)(
    'warns that there is no safety copy while the text is %s and the browser refused one',
    (status) => {
      show(status, true);

      expect(screen.getByRole('alert')).toHaveTextContent(WARNING);
    },
  );

  it.each(['saved', 'saving'] as const)('does not warn while the status is %s', (status) => {
    show(status, true);

    expect(screen.queryByText(WARNING)).not.toBeInTheDocument();
  });

  it('does not warn when the browser keeps the copy', () => {
    show('unsaved');

    expect(screen.queryByText(WARNING)).not.toBeInTheDocument();
  });
});

describe('SaveStatus on a phone', () => {
  afterEach(() => vi.unstubAllGlobals());

  function showOnPhone(status: Status, retryNow = vi.fn(), backupFailed = false) {
    stubWindowWidth(390);
    render(<SaveStatus saving={fakeSaving({ status, revision: 5, backupFailed, retryNow })} />);
  }

  it.each([
    ['saved', 'Saved, revision 5', 'check'],
    ['unsaved', 'Unsaved changes', 'dot-filled'],
    ['saving', 'Saving…', 'recheck'],
  ] as const)('is an icon named by the status when it is %s, and the words stay out of sight', (status, name, icon) => {
    showOnPhone(status);

    const indicator = screen.getByRole('button', { name });
    expect(indicator.querySelector(`svg[data-icon="${icon}"]`)).not.toBeNull();
    expect(indicator).toHaveAttribute('aria-expanded', 'false');
    expect(indicator.closest('.save-state')?.querySelector('.visually-hidden')).not.toBeNull();
  });

  it('shows the words on a tap, and hides them on the next', async () => {
    showOnPhone('saved');
    const words = () => document.querySelector('.save-state__words');

    await userEvent.click(screen.getByRole('button', { name: 'Saved, revision 5' }));
    expect(screen.getByRole('button', { name: 'Saved, revision 5' })).toHaveAttribute('aria-expanded', 'true');
    expect(words()).not.toHaveClass('visually-hidden');
    expect(words()).toHaveTextContent('Saved, revision 5');

    await userEvent.click(screen.getByRole('button', { name: 'Saved, revision 5' }));
    expect(words()).toHaveClass('visually-hidden');
  });

  it.each([
    ['conflict', 'Not saved: changed elsewhere'],
    ['invalid', 'Not saved'],
    ['signed-out', 'Not saved: you were signed out'],
  ] as const)('says a problem in words without being asked: %s', (status, text) => {
    showOnPhone(status);

    expect(document.querySelector('.save-state__words')).not.toHaveClass('visually-hidden');
    expect(screen.getAllByText(text).length).toBeGreaterThan(0);
    expect(screen.getByRole('button', { name: text })).toHaveClass('save-indicator--problem');
  });

  it('offers Retry now beside the words when the connection is down', async () => {
    const retryNow = vi.fn();
    showOnPhone('offline', retryNow);

    await userEvent.click(screen.getByRole('button', { name: 'Retry now' }));

    expect(retryNow).toHaveBeenCalledTimes(1);
  });

  it('says in words that there is no safety copy', () => {
    showOnPhone('unsaved', vi.fn(), true);

    expect(screen.getByRole('alert')).toHaveTextContent(WARNING);
    expect(document.querySelector('.save-state__words')).not.toHaveClass('visually-hidden');
  });

  it('keeps the live region the end-to-end tests and screen readers rely on', () => {
    showOnPhone('saved');

    expect(document.querySelector('[aria-live="polite"]')).toHaveTextContent('Saved, revision 5');
  });
});
