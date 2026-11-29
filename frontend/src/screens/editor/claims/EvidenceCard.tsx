import type { Evidence, EvidenceStance } from '@/api/claims';
import { buildPath, Link } from '@/app/router';
import { Button } from '@/ui/Button';
import { Icon, type IconName } from '@/ui/Icon';

import { locatorInWords } from '../../sources/describe';
import { selectionSearch } from '../../sources/selection';

import { splitAtQuote } from './quote';

const STANCE: Record<EvidenceStance, { word: string; icon: IconName }> = {
  supports: { word: 'Supports', icon: 'check' },
  contradicts: { word: 'Contradicts', icon: 'contradicted' },
  cited: { word: 'Linked by you, not checked', icon: 'link' },
};

function Passage({ text, quote }: { text: string; quote: string | null }) {
  const split = quote === null ? null : splitAtQuote(text, quote);
  if (split === null) return <p className="evidence-card__text">{text}</p>;
  return (
    <p className="evidence-card__text">
      {split.before}
      <mark className="evidence-card__quote">{split.quote}</mark>
      {split.after}
    </p>
  );
}

interface EvidenceCardProps {
  projectId: string;
  evidence: Evidence;
  busy: boolean;
  onRemove: () => void;
}

/** One linked passage: where it is, what it says, how it relates to the sentence, and the way to the original. */
export function EvidenceCard({ projectId, evidence, busy, onRemove }: EvidenceCardProps) {
  const where = locatorInWords(evidence.locator);
  const wholeFile = evidence.segment_ordinal === null;
  const stance = STANCE[evidence.stance];
  const original = `${buildPath('/projects/:projectId/sources', { projectId })}${selectionSearch(
    evidence.source.id,
    evidence.source_revision_ordinal,
    evidence.segment_ordinal ?? undefined,
  )}`;

  return (
    <li className={`evidence-card evidence-card--${evidence.stance}`}>
      <div className="evidence-card__head">{`${evidence.source.name} · revision ${evidence.source_revision_ordinal} · ${where}`}</div>
      <div className="evidence-card__body">
        {evidence.segment_text !== null ? <Passage text={evidence.segment_text} quote={evidence.quote} /> : null}
        {wholeFile && evidence.note ? <p>{evidence.note}</p> : null}
        <p className={`evidence-card__stance evidence-card__stance--${evidence.stance}`}>
          <Icon name={stance.icon} size={15} />
          {stance.word}
        </p>
        {evidence.stale ? (
          <p className="evidence-card__stale">
            <Icon name="warning" size={15} />
            This passage changed in a later revision of the source.
          </p>
        ) : null}
      </div>
      <div className="evidence-card__foot">
        <Link to={original}>{wholeFile ? 'Open the original' : `Open the original at ${where}`}</Link>
        <Button variant="quiet" size="sm" aria-disabled={busy} onClick={onRemove}>
          Remove link
        </Button>
      </div>
    </li>
  );
}
