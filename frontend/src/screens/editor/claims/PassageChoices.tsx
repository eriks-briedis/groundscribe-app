import type { EvidenceCandidates } from '@/api/claims';
import { RadioGroup, type RadioOption } from '@/ui/Radio';

import { locatorInWords } from '../../sources/describe';

/** A passage of a read source, or a whole file that cannot be read. */
export type Choice =
  | { kind: 'passage'; sourceId: string; revision: number; segment: number }
  | { kind: 'file'; sourceId: string; revision: number };

const keyOf = (choice: Choice) =>
  choice.kind === 'passage' ? `${choice.sourceId}:${choice.revision}:${choice.segment}` : `${choice.sourceId}:${choice.revision}:file`;

const UNREADABLE = 'Not readable as text. Link it by hand with a note saying what it shows. It cannot be checked automatically.';

function optionsOf(found: EvidenceCandidates): { options: RadioOption[]; choices: Map<string, Choice> } {
  const options: RadioOption[] = [];
  const choices = new Map<string, Choice>();
  for (const hit of found.hits) {
    const choice: Choice = { kind: 'passage', sourceId: hit.source.id, revision: hit.revision_ordinal, segment: hit.segment.ordinal };
    choices.set(keyOf(choice), choice);
    options.push({
      value: keyOf(choice),
      label: <span className="mono passage-choice__where">{`${hit.source.name} · ${locatorInWords(hit.segment.locator)}`}</span>,
      description: <span className="passage-choice__text">{hit.segment.text}</span>,
    });
  }
  for (const file of found.unreadable) {
    const choice: Choice = { kind: 'file', sourceId: file.source.id, revision: file.revision_ordinal };
    choices.set(keyOf(choice), choice);
    options.push({ value: keyOf(choice), label: <span className="mono passage-choice__where">{`${file.source.name} · whole file`}</span>, description: UNREADABLE });
  }
  return { options, choices };
}

interface PassageChoicesProps {
  found: EvidenceCandidates;
  chosen: Choice | null;
  onChoose: (choice: Choice) => void;
}

/** What the search found, as one group of choices; the passages first, then the files that cannot be searched. */
export function PassageChoices({ found, chosen, onChoose }: PassageChoicesProps) {
  const { options, choices } = optionsOf(found);
  if (options.length === 0) return <p className="muted">No passage mentions this. Try other words, or add a source.</p>;
  return (
    <RadioGroup
      legend="Passages that mention it"
      variant="card"
      options={options}
      value={chosen === null ? null : keyOf(chosen)}
      onChange={(key) => {
        const choice = choices.get(key);
        if (choice) onChoose(choice);
      }}
    />
  );
}
