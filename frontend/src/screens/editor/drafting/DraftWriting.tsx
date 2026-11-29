import { Button } from '@/ui/Button';
import { Spinner } from '@/ui/Spinner';

import { StreamPreview } from '../StreamPreview';

import type { ProjectDraft } from './useDraft';

/** The draft while it is written: how far it is, a way to stop it, and the text as it arrives. */
export function DraftWriting({ draft }: { draft: ProjectDraft }) {
  return (
    <section className="draft-writing" aria-label="The draft being written">
      <div className="draft-writing__head">
        <Spinner label="Writing the draft…" size={16} showLabel />
        <span className="muted">{`about ${draft.words} words so far`}</span>
        <Button variant="secondary" size="sm" aria-disabled={draft.stopping || undefined} onClick={() => void draft.stop()}>
          Stop
        </Button>
      </div>
      {draft.problem !== null ? (
        <p className="failure" role="alert">
          {draft.problem}
        </p>
      ) : null}
      <details className="draft-writing__preview">
        <summary>Show the text as it arrives</summary>
        <StreamPreview text={draft.text} label="The draft so far" />
      </details>
    </section>
  );
}
