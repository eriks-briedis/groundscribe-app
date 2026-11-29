import { useState } from 'react';

import type { Claim, ResolutionReason } from '@/api/claims';
import { ApiError } from '@/api/client';
import { Button } from '@/ui/Button';
import { Dialog } from '@/ui/Dialog';
import { RadioGroup, type RadioOption } from '@/ui/Radio';
import { TextArea } from '@/ui/TextArea';

import { locatorInWords } from '../../sources/describe';

import { StatusBadge } from './StatusBadge';
import type { ProjectClaimsState } from './useProjectClaims';

const REASONS: readonly RadioOption<ResolutionReason>[] = [
  { value: 'source_wrong', label: 'The source is wrong or out of date' },
  { value: 'evidence_elsewhere', label: 'I have evidence that I cannot add as a source' },
  { value: 'interpretation', label: 'This is my interpretation, not a factual claim' },
  { value: 'other', label: 'Something else' },
];

function FirstLink({ claim }: { claim: Claim }) {
  const link = claim.evidence[0];
  if (link === undefined) return null;
  const where = `${link.source.name} · revision ${link.source_revision_ordinal} · ${locatorInWords(link.locator)}`;
  return <span className="mono muted">{link.quote ? `${where}: ${link.quote}` : where}</span>;
}

interface ResolveDialogProps {
  claim: Claim;
  claims: ProjectClaimsState;
  onClose: () => void;
}

/** Keeps a sentence as it is, for a reason that stays in its history. */
export function ResolveDialog({ claim, claims, onClose }: ResolveDialogProps) {
  const [reason, setReason] = useState<ResolutionReason | null>(null);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<ApiError | null>(null);
  const noteError = failure?.field === 'note' ? failure.detail : undefined;

  const resolve = async () => {
    if (reason === null || busy) return;
    setBusy(true);
    setFailure(null);
    try {
      await claims.resolve(claim.id, reason, note.trim() === '' ? null : note.trim());
      onClose();
    } catch (error) {
      setFailure(error instanceof ApiError ? error : new ApiError(0, 'That did not work. Try again.'));
      setBusy(false);
    }
  };

  return (
    <Dialog
      open
      onClose={onClose}
      title="Keep as written and resolve"
      footer={
        <>
          <Button size="lg" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="lg" aria-disabled={reason === null || busy} onClick={() => void resolve()}>
            Resolve finding
          </Button>
        </>
      }
    >
      <div className="resolve">
        <div className="claim-quote">
          <p className="claim-quote__text">{claim.text}</p>
          <StatusBadge status={claim.state} variant="plain" />
          <FirstLink claim={claim} />
        </div>
        <RadioGroup legend="Why does the sentence stay?" options={REASONS} value={reason} onChange={setReason} />
        <TextArea label="Note for the history" value={note} error={noteError} onChange={(event) => setNote(event.target.value)} />
        {failure !== null && noteError === undefined ? <p className="failure" role="alert">{failure.detail}</p> : null}
        <ul className="muted resolve__effects">
          <li>The finding is marked Resolved by you. It stays in the history with this note.</li>
          <li>It opens again if the sentence or the source line changes.</li>
          <li>Resolving is never required to save or export.</li>
        </ul>
      </div>
    </Dialog>
  );
}
