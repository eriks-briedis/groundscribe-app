import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';

import { Button } from './Button';
import { Dialog } from './Dialog';

function Harness({ onClose = () => undefined }: { onClose?: () => void }) {
  const [open, setOpen] = useState(false);
  const close = () => {
    onClose();
    setOpen(false);
  };
  return (
    <>
      <Button onClick={() => setOpen(true)}>Attach other evidence</Button>
      <Dialog
        open={open}
        onClose={close}
        title="Attach evidence"
        description="Attaching links the passage to the sentence."
        footer={
          <>
            <Button onClick={close}>Cancel</Button>
            <Button variant="primary">Attach and recheck</Button>
          </>
        }
      >
        <label>
          Find a passage <input type="search" />
        </label>
      </Dialog>
    </>
  );
}

describe('Dialog', () => {
  it('fills the window when it is asked to, and takes another class for its own layout', () => {
    render(
      <Dialog open onClose={() => undefined} title="Review" width="full" className="dialog--review">
        Body
      </Dialog>,
    );

    const dialog = screen.getByRole('dialog', { name: 'Review' });
    expect(dialog).toHaveClass('dialog', 'dialog--full', 'dialog--review');
    expect(dialog.style.maxWidth).toBe('');
  });

  it('scrolls its body between the title and the buttons when it is asked to', () => {
    render(
      <Dialog open onClose={() => undefined} title="Table" scrollBody footer={<Button>Insert</Button>}>
        Body
      </Dialog>,
    );

    expect(screen.getByRole('dialog', { name: 'Table' })).toHaveClass('dialog--bounded');
    expect(screen.getByText('Body')).toHaveClass('dialog__body', 'scroll-box');
  });

  it('renders nothing while closed', () => {
    render(<Harness />);

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('is a named, described modal that takes focus when it opens', async () => {
    render(<Harness />);

    await userEvent.click(screen.getByRole('button', { name: 'Attach other evidence' }));

    const dialog = screen.getByRole('dialog', { name: 'Attach evidence' });
    expect(dialog).toHaveAttribute('aria-modal', 'true');
    expect(dialog).toHaveAccessibleDescription('Attaching links the passage to the sentence.');
    expect(screen.getByRole('searchbox')).toHaveFocus();
  });

  it('keeps Tab inside, in both directions', async () => {
    render(<Harness />);
    await userEvent.click(screen.getByRole('button', { name: 'Attach other evidence' }));

    await userEvent.tab({ shift: true });
    expect(screen.getByRole('button', { name: 'Attach and recheck' })).toHaveFocus();

    await userEvent.tab();
    expect(screen.getByRole('searchbox')).toHaveFocus();

    await userEvent.tab();
    await userEvent.tab();
    await userEvent.tab();
    expect(screen.getByRole('searchbox')).toHaveFocus();
  });

  it('closes on Escape and gives focus back to what opened it', async () => {
    const onClose = vi.fn();
    render(<Harness onClose={onClose} />);
    const opener = screen.getByRole('button', { name: 'Attach other evidence' });
    await userEvent.click(opener);

    await userEvent.keyboard('{Escape}');

    expect(onClose).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(opener).toHaveFocus();
  });

  it('gives focus to the labelled region around the opener when the action it started has removed the opener', async () => {
    function Replacing() {
      const [done, setDone] = useState(false);
      const [open, setOpen] = useState(false);
      return (
        <aside aria-label="Evidence">
          {done ? <Button key="reopen">Reopen</Button> : <Button key="resolve" onClick={() => setOpen(true)}>Resolve</Button>}
          <Dialog
            open={open}
            onClose={() => setOpen(false)}
            title="Resolve"
            footer={
              <Button
                onClick={() => {
                  setDone(true);
                  setOpen(false);
                }}
              >
                Resolve finding
              </Button>
            }
          >
            <p>Why?</p>
          </Dialog>
        </aside>
      );
    }
    render(<Replacing />);
    await userEvent.click(screen.getByRole('button', { name: 'Resolve' }));

    await userEvent.click(screen.getByRole('button', { name: 'Resolve finding' }));

    expect(screen.queryByRole('button', { name: 'Resolve' })).not.toBeInTheDocument();
    expect(screen.getByRole('complementary', { name: 'Evidence' })).toHaveFocus();
  });

  it('closes on a backdrop click but not on a click inside', async () => {
    const onClose = vi.fn();
    render(<Harness onClose={onClose} />);
    await userEvent.click(screen.getByRole('button', { name: 'Attach other evidence' }));

    await userEvent.click(screen.getByRole('dialog'));
    expect(onClose).not.toHaveBeenCalled();

    await userEvent.click(screen.getByTestId('dialog-backdrop'));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('stops the page behind from scrolling while open', async () => {
    render(<Harness />);
    await userEvent.click(screen.getByRole('button', { name: 'Attach other evidence' }));
    expect(document.body.style.overflow).toBe('hidden');

    await userEvent.keyboard('{Escape}');
    expect(document.body.style.overflow).toBe('');
  });

  it('has a Close button beside the title when asked, for a phone, which has no Escape key', async () => {
    const onClose = vi.fn();
    render(
      <Dialog open onClose={onClose} title="Comments" closeButton>
        <p>Nothing yet.</p>
      </Dialog>,
    );

    await userEvent.click(screen.getByRole('button', { name: 'Close' }));

    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('has no Close button unless asked', () => {
    render(
      <Dialog open onClose={() => undefined} title="Comments">
        <p>Nothing yet.</p>
      </Dialog>,
    );

    expect(screen.queryByRole('button', { name: 'Close' })).not.toBeInTheDocument();
  });
});
