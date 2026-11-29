import type { Source } from '@/api/sources';
import { Checkbox } from '@/ui/Checkbox';

import type { SourceChoice } from './useSourceChoice';

const name = (source: Source) => <span className="mono">{source.name}</span>;

/** A source that cannot be chosen yet, and why. */
function Unavailable({ source, reason }: { source: Source; reason: string }) {
  return <Checkbox disabled readOnly checked={false} label={name(source)} description={reason} />;
}

function SourceChoiceRow({ source, choice }: { source: Source; choice: SourceChoice }) {
  switch (source.revision.status) {
    case 'processing':
      return <Unavailable source={source} reason="Still being read. Available when it finishes." />;
    case 'unreadable':
    case 'failed':
      return <Unavailable source={source} reason="Could not be read." />;
    case 'ready':
      return <Checkbox checked={choice.isChosen(source)} onChange={() => choice.toggle(source.id)} label={name(source)} />;
  }
}

/** One checkbox row for each source. */
export function SourceChoices({ sources, choice }: { sources: readonly Source[]; choice: SourceChoice }) {
  return (
    <>
      {sources.map((source) => (
        <SourceChoiceRow key={source.id} source={source} choice={choice} />
      ))}
    </>
  );
}
