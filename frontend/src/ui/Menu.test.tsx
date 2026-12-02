import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { Menu } from './Menu';

function show() {
  const onRename = vi.fn();
  const onRemove = vi.fn();
  render(
    <>
      <button type="button">Outside</button>
      <Menu
        label="More actions for notes.md"
        items={[
          { id: 'rename', label: 'Rename', onSelect: onRename },
          { id: 'download', label: 'Download original', href: '/api/original' },
          { id: 'remove', label: 'Remove', onSelect: onRemove, danger: true },
        ]}
      />
    </>,
  );
  return { onRename, onRemove };
}

const trigger = () => screen.getByRole('button', { name: 'More actions for notes.md' });

describe('Menu', () => {
  it('is a closed button that names itself and says it opens a menu', () => {
    show();

    expect(trigger()).toHaveAttribute('aria-haspopup', 'menu');
    expect(trigger()).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('says each time it is opened, and not when it closes', async () => {
    const onOpen = vi.fn();
    render(<Menu label="Switch" items={[{ id: 'one', label: 'One', onSelect: vi.fn() }]} onOpen={onOpen} />);
    const button = screen.getByRole('button', { name: 'Switch' });

    expect(onOpen).not.toHaveBeenCalled();
    await userEvent.click(button);
    expect(onOpen).toHaveBeenCalledTimes(1);
    await userEvent.keyboard('{Escape}');
    expect(onOpen).toHaveBeenCalledTimes(1);
    await userEvent.click(button);
    expect(onOpen).toHaveBeenCalledTimes(2);
  });

  it('opens on a click, says so, and puts focus on the first item', async () => {
    show();

    await userEvent.click(trigger());

    expect(trigger()).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('menu', { name: 'More actions for notes.md' })).toBeInTheDocument();
    expect(screen.getAllByRole('menuitem').map((item) => item.textContent)).toEqual(['Rename', 'Download original', 'Remove']);
    expect(screen.getByRole('menuitem', { name: 'Rename' })).toHaveFocus();
  });

  it('opens with the down arrow from the button', async () => {
    show();
    trigger().focus();

    await userEvent.keyboard('{ArrowDown}');

    expect(screen.getByRole('menuitem', { name: 'Rename' })).toHaveFocus();
  });

  it('moves between items with the arrow keys, wrapping, and to the ends with Home and End', async () => {
    show();
    await userEvent.click(trigger());

    await userEvent.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: 'Download original' })).toHaveFocus();
    await userEvent.keyboard('{End}');
    expect(screen.getByRole('menuitem', { name: 'Remove' })).toHaveFocus();
    await userEvent.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: 'Rename' })).toHaveFocus();
    await userEvent.keyboard('{ArrowUp}');
    expect(screen.getByRole('menuitem', { name: 'Remove' })).toHaveFocus();
    await userEvent.keyboard('{Home}');
    expect(screen.getByRole('menuitem', { name: 'Rename' })).toHaveFocus();
  });

  it('closes on Escape and gives focus back to the button', async () => {
    show();
    await userEvent.click(trigger());

    await userEvent.keyboard('{Escape}');

    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(trigger()).toHaveFocus();
    expect(trigger()).toHaveAttribute('aria-expanded', 'false');
  });

  it('closes on Tab without losing the place', async () => {
    show();
    await userEvent.click(trigger());

    await userEvent.keyboard('{Tab}');

    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(trigger()).toHaveFocus();
  });

  it('closes on a click outside', async () => {
    show();
    await userEvent.click(trigger());

    await userEvent.click(screen.getByRole('button', { name: 'Outside' }));

    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('closes on a second click on the button', async () => {
    show();
    await userEvent.click(trigger());

    await userEvent.click(trigger());

    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('does the action of the chosen item, closes, and leaves focus on the button', async () => {
    const { onRename, onRemove } = show();
    await userEvent.click(trigger());

    await userEvent.click(screen.getByRole('menuitem', { name: 'Rename' }));

    expect(onRename).toHaveBeenCalledTimes(1);
    expect(onRemove).not.toHaveBeenCalled();
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(trigger()).toHaveFocus();
  });

  it('chooses the focused item with Enter', async () => {
    const { onRename } = show();
    await userEvent.click(trigger());

    await userEvent.keyboard('{Enter}');

    expect(onRename).toHaveBeenCalledTimes(1);
  });

  it('shows an item with an address as a link the browser follows, and closes when it is used', async () => {
    show();
    await userEvent.click(trigger());

    const link = screen.getByRole('menuitem', { name: 'Download original' });
    expect(link).toHaveAttribute('href', '/api/original');
    link.addEventListener('click', (event) => event.preventDefault());
    await userEvent.click(link);

    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('marks the page the person is on, and the choice in force, for assistive technology and the eye', async () => {
    render(
      <Menu
        label="More"
        items={[
          { id: 'editor', label: 'Editor', current: true, onSelect: () => undefined },
          { id: 'export', label: 'Export', onSelect: () => undefined },
          { id: 'light', label: 'Light theme', checked: true, onSelect: () => undefined },
          { id: 'dark', label: 'Dark theme', checked: false, onSelect: () => undefined },
        ]}
      />,
    );
    await userEvent.click(screen.getByRole('button', { name: 'More' }));

    expect(screen.getByRole('menuitem', { name: 'Editor' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('menuitem', { name: 'Editor' }).querySelector('svg')).not.toBeNull();
    expect(screen.getByRole('menuitem', { name: 'Export' })).not.toHaveAttribute('aria-current');
    expect(screen.getByRole('menuitemradio', { name: 'Light theme' })).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByRole('menuitemradio', { name: 'Dark theme' })).toHaveAttribute('aria-checked', 'false');
  });

  it('draws a line where the group changes, and keeps the arrow keys moving over the radio items too', async () => {
    render(
      <Menu
        label="More"
        items={[
          { id: 'a', label: 'A', group: 'one', onSelect: () => undefined },
          { id: 'b', label: 'B', group: 'one', onSelect: () => undefined },
          { id: 'c', label: 'C', group: 'two', checked: true, onSelect: () => undefined },
        ]}
      />,
    );
    await userEvent.click(screen.getByRole('button', { name: 'More' }));

    expect(screen.getAllByRole('separator')).toHaveLength(1);
    await userEvent.keyboard('{End}');
    expect(screen.getByRole('menuitemradio', { name: 'C' })).toHaveFocus();
  });

  it('shows the glyph it is given and still names itself by its label', () => {
    render(<Menu label="Switch article" glyph="▾" items={[{ id: 'a', label: 'A', onSelect: () => undefined }]} />);

    expect(screen.getByRole('button', { name: 'Switch article' })).toHaveTextContent('▾');
  });
});
