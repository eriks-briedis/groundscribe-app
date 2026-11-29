import { Button } from '@/ui/Button';
import { Spinner } from '@/ui/Spinner';

import type { ProjectSources } from '../sources/useProjectSources';

import { AddSources } from './AddSources';
import { SourceChoices } from './SourceChoices';
import type { SourceChoice } from './useSourceChoice';

const NO_SOURCES = 'No sources yet. The draft is written from your pointers alone, with a visible TODO wherever a fact is needed.';

/** Files on their way, and the ones the server did not take. */
function Uploads({ sources }: { sources: ProjectSources }) {
  return (
    <>
      {sources.uploads.map((upload) =>
        upload.error === null ? (
          <p key={upload.id} className="draft-upload">
            <span className="mono">{upload.name}</span>
            <Spinner label="Uploading…" size={14} showLabel />
          </p>
        ) : (
          <div key={upload.id} className="draft-upload" role="alert">
            <span className="mono">{upload.name}</span>
            <span className="failure">{`Not added: ${upload.error}`}</span>
            <span className="draft-upload__actions">
              <Button variant="quiet" size="sm" aria-label={`Try again with ${upload.name}`} onClick={() => sources.tryAgain(upload.id)}>
                Try again
              </Button>
              <Button variant="quiet" size="sm" aria-label={`Remove ${upload.name}`} onClick={() => sources.dismiss(upload.id)}>
                Remove
              </Button>
            </span>
          </div>
        ),
      )}
    </>
  );
}

interface SourcePickerProps {
  sources: ProjectSources;
  choice: SourceChoice;
  /** The server's sentence for a choice it would not take. */
  problem: string | null;
}

/** The side of the brief: which sources the draft may draw on, and how to add more. */
export function SourcePicker({ sources, choice, problem }: SourcePickerProps) {
  const evidence = sources.sources.filter((source) => source.role !== 'draft');
  const examples = sources.sources.filter((source) => source.role === 'draft');
  const none = !sources.loading && sources.error === null && sources.sources.length === 0 && sources.uploads.length === 0;

  return (
    <fieldset className="draft-sources card" aria-describedby={problem !== null ? 'draft-sources-problem' : undefined}>
      <legend className="draft-sources__legend">Sources to draw on</legend>
      {sources.loading ? <Spinner label="Loading the sources" showLabel /> : null}
      {sources.error !== null ? (
        <>
          <p className="muted">The sources could not be loaded.</p>
          <Button variant="quiet" size="sm" onClick={sources.reload}>
            Try again
          </Button>
        </>
      ) : null}
      {none ? <p className="muted">{NO_SOURCES}</p> : null}
      <SourceChoices sources={evidence} choice={choice} />
      {examples.length > 0 ? (
        <div role="group" aria-labelledby="draft-examples" className="draft-sources__examples">
          <h3 id="draft-examples" className="eyebrow">
            Writing examples
          </h3>
          <p className="muted">Used for voice, not as evidence.</p>
          <SourceChoices sources={examples} choice={choice} />
        </div>
      ) : null}
      <Uploads sources={sources} />
      {problem !== null ? (
        <p id="draft-sources-problem" className="failure" role="alert">
          {problem}
        </p>
      ) : null}
      <AddSources sources={sources} />
    </fieldset>
  );
}
