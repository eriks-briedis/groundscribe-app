import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ExportActions } from './ExportActions';

const clipboard = { writeText: vi.fn() };

function renderActions() {
  render(<ExportActions fileName="notes.md" markdown="# Notes" preview={{ current: null }} />);
}

const copy = () => act(async () => void fireEvent.click(screen.getByRole('button', { name: 'Copy Markdown' })));

beforeEach(() => {
  vi.useFakeTimers();
  clipboard.writeText.mockResolvedValue(undefined);
  vi.stubGlobal('navigator', { ...navigator, clipboard });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('ExportActions', () => {
  it('stops saying Copied after a few seconds', async () => {
    renderActions();

    await copy();
    expect(screen.getByRole('status')).toHaveTextContent('Copied');
    await act(async () => void vi.advanceTimersByTime(3000));
    expect(screen.getByRole('status')).toHaveTextContent('Copied');
    await act(async () => void vi.advanceTimersByTime(1500));

    expect(screen.getByRole('status')).toBeEmptyDOMElement();
  });

  it('does not take the Ctrl+C hint back on a timer', async () => {
    clipboard.writeText.mockRejectedValue(new Error('denied'));
    renderActions();

    await copy();
    await act(async () => void vi.advanceTimersByTime(60_000));

    expect(screen.getByRole('status')).toHaveTextContent('Press Ctrl+C to copy');
  });
});
