import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { ApiError } from '@/api/client';

import { ConfirmDialog } from './ConfirmDialog';

function open(onConfirm: () => Promise<void>, onClose = vi.fn()) {
  render(
    <ConfirmDialog
      title="Delete this project?"
      consequence="This cannot be undone."
      confirmLabel="Delete project"
      danger
      onConfirm={onConfirm}
      onClose={onClose}
    />,
  );
  return onClose;
}

describe('ConfirmDialog', () => {
  it('states the consequence as the dialog description', () => {
    open(async () => undefined);

    expect(screen.getByRole('dialog', { name: 'Delete this project?' })).toHaveAccessibleDescription(
      'This cannot be undone.',
    );
  });

  it('does nothing but close on Cancel', async () => {
    const onConfirm = vi.fn();
    const onClose = open(onConfirm);

    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }));

    expect(onClose).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it('runs the action on confirm and leaves closing to it', async () => {
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    const onClose = open(onConfirm);

    await userEvent.click(screen.getByRole('button', { name: 'Delete project' }));

    expect(onConfirm).toHaveBeenCalledTimes(1);
    expect(onClose).not.toHaveBeenCalled();
  });

  it('stays open and says why when the action is refused', async () => {
    open(() => Promise.reject(new ApiError(404, 'No such project.')));

    await userEvent.click(screen.getByRole('button', { name: 'Delete project' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('No such project.');
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });
});
