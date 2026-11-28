import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { ApiError } from '@/api/client';

import { InlineRename } from './InlineRename';

function open(onSave = vi.fn().mockResolvedValue(undefined), buttons = false) {
  const onClose = vi.fn();
  render(
    <>
      <InlineRename title="Chunk overlap" label="Project title" buttons={buttons} onSave={onSave} onClose={onClose} />
      <button type="button">Elsewhere</button>
    </>,
  );
  return { onSave, onClose };
}

describe('InlineRename', () => {
  it('starts focused with the whole title selected', () => {
    open();

    const field = screen.getByRole<HTMLInputElement>('textbox', { name: 'Project title' });
    expect(field).toHaveFocus();
    expect(field.selectionStart).toBe(0);
    expect(field.selectionEnd).toBe('Chunk overlap'.length);
  });

  it('saves the trimmed title on Enter and closes', async () => {
    const { onSave, onClose } = open();

    await userEvent.keyboard('  A first look {Enter}');

    expect(onSave).toHaveBeenCalledWith('A first look');
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('cancels on Escape without saving, even though the field then loses focus', async () => {
    const { onSave, onClose } = open();

    await userEvent.keyboard('A first look{Escape}');
    await userEvent.click(screen.getByRole('button', { name: 'Elsewhere' }));

    expect(onSave).not.toHaveBeenCalled();
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('saves when focus leaves a field that has no buttons', async () => {
    const { onSave } = open();

    await userEvent.keyboard('A first look');
    await userEvent.click(screen.getByRole('button', { name: 'Elsewhere' }));

    expect(onSave).toHaveBeenCalledWith('A first look');
  });

  it('does not save when focus leaves a field that has buttons', async () => {
    const { onSave } = open(undefined, true);

    await userEvent.keyboard('A first look');
    await userEvent.click(screen.getByRole('button', { name: 'Elsewhere' }));

    expect(onSave).not.toHaveBeenCalled();
  });

  it('stays open and says why when the title is refused', async () => {
    const { onClose } = open(vi.fn().mockRejectedValue(new ApiError(422, 'The title cannot be empty.')));

    await userEvent.keyboard('{Backspace}{Enter}');

    expect(await screen.findByRole('alert')).toHaveTextContent('The title cannot be empty.');
    expect(onClose).not.toHaveBeenCalled();
  });
});
