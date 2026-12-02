import { useState } from 'react';

import type { ArticleRef } from '@/api/articles';
import type { Claim } from '@/api/claims';
import { ApiError } from '@/api/client';
import { buildPath } from '@/app/router';
import { Button } from '@/ui/Button';
import { Dialog } from '@/ui/Dialog';
import { Spinner } from '@/ui/Spinner';
import { TextField } from '@/ui/TextField';

import { LeavingLink } from '../LeavingLink';

import { PassageChoices, type Choice } from './PassageChoices';
import { StatusBadge } from './StatusBadge';
import { useEvidenceCandidates } from './useEvidenceCandidates';
import type { ArticleClaimsState } from './useArticleClaims';

interface AttachEvidenceDialogProps {
  article: ArticleRef;
  claim: Claim;
  claims: ArticleClaimsState;
  onClose: () => void;
}

/** Links a passage of a source, or a file that cannot be read, to the sentence, and has it checked again. */
export function AttachEvidenceDialog({ article, claim, claims, onClose }: AttachEvidenceDialogProps) {
  const [query, setQuery] = useState('');
  const [chosen, setChosen] = useState<Choice | null>(null);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<ApiError | null>(null);
  const { found, failed } = useEvidenceCandidates(article, claim.id, query);

  const wholeFile = chosen?.kind === 'file';
  const ready = chosen !== null && (!wholeFile || note.trim() !== '');
  const noteError = failure?.field === 'note' ? failure.detail : undefined;

  const attach = async () => {
    if (chosen === null || busy) return;
    setBusy(true);
    setFailure(null);
    try {
      await claims.attach(claim.id, {
        source_id: chosen.sourceId,
        revision_ordinal: chosen.revision,
        segment_ordinal: chosen.kind === 'passage' ? chosen.segment : null,
        ...(chosen.kind === 'file' ? { note: note.trim() } : {}),
      });
      if (claims.canCheck) await claims.recheck(claim.id);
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
      title="Attach evidence"
      footer={
        <>
          <Button size="lg" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="lg" aria-disabled={!ready || busy} onClick={() => void attach()}>
            Attach and recheck
          </Button>
        </>
      }
    >
      <div className="attach">
        <div className="claim-quote">
          <p className="claim-quote__text">{claim.text}</p>
          <StatusBadge status={claim.state} variant="plain" />
        </div>
        <div className="attach__search">
          <TextField
            label="Find a passage in your sources"
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          <LeavingLink to={buildPath('/projects/:projectId/sources', { projectId: article.projectId })} variant="secondary" size="lg" saving={claims.saving}>
            Add a new source
          </LeavingLink>
        </div>
        {failed ? <p className="failure">The sources could not be searched. Try again.</p> : null}
        {found === null && !failed ? <Spinner label="Searching…" showLabel /> : null}
        {found !== null ? <PassageChoices found={found} chosen={chosen} onChoose={setChosen} /> : null}
        {wholeFile ? <TextField label="What does it show?" value={note} error={noteError} onChange={(event) => setNote(event.target.value)} /> : null}
        {failure !== null && noteError === undefined ? <p className="failure" role="alert">{failure.detail}</p> : null}
        <p className="muted">
          Attaching links the passage to the sentence. It does not mark the claim as supported. The claim is checked again
          against the passage you pick, and the result may still be a finding.
        </p>
      </div>
    </Dialog>
  );
}
