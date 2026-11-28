import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import type { SaveStatus as Status } from './documentSaver';
import { SaveStatus } from './SaveStatus';
import type { DocumentSaving } from './useDocumentSaving';

const WARNING = 'This browser cannot keep a safety copy. Do not close the tab until it says Saved.';

function show(status: Status, backupFailed = false) {
  const saving = { status, revision: 5, backupFailed, retryNow: () => undefined } as DocumentSaving;
  render(<SaveStatus saving={saving} />);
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
