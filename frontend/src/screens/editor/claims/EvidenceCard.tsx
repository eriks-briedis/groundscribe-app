import type { Evidence, EvidenceStance } from '@/api/claims';
import { buildPath } from '@/app/router';
import { Button } from '@/ui/Button';
import { Icon, type IconName } from '@/ui/Icon';

import { locatorInWords } from '../../sources/describe';
import { selectionSearch } from '../../sources/selection';
import { LeavingTextLink, type LeavingSaving } from '../LeavingLink';

import { splitAtQuote } from './quote';

const STANCE: Record<EvidenceStance, { word: string; icon: IconName }> = {
  supports: { word: 'Supports', icon: 'check' },
  contradicts: { word: 'Contradicts', icon: 'contradicted' },
  cited: { word: 'Linked by you, not checked', icon: 'link' },
};

/** The writer's own link, once a check has read it, is said in one sentence: who linked it, and what it came to. */
const AUTHOR_STANCE: Record<Exclude<EvidenceStance, 'cited'>, string> = {
  supports: 'Linked by you. Supports the sentence.',
  contradicts: 'Linked by you. Disagrees with the sentence.',
};

function stanceWord({ stance, attached_by: attachedBy }: Evidence): string {
  return attachedBy === 'author' && stance !== 'cited' ? AUTHOR_STANCE[stance] : STANCE[stance].word;
}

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

/** Why a link no longer points at what it did. */
function StaleNote({ fromDraft }: { fromDraft: boolean }) {
  return (
    <p className="evidence-card__stale">
      <Icon name="warning" size={15} />
      {fromDraft
        ? 'This source is now marked as an existing draft, so it no longer counts as evidence.'
        : 'This passage changed in a later revision of the source.'}
    </p>
  );
}

interface EvidenceCardProps {
  projectId: string;
  evidence: Evidence;
  /** The source is now an existing draft the writer brought, which is never evidence. */
  fromDraft: boolean;
  saving: LeavingSaving;
  busy: boolean;
  onRemove: () => void;
}

/** One linked passage: where it is, what it says, how it relates to the sentence, and the way to the original. */
export function EvidenceCard({ projectId, evidence, fromDraft, saving, busy, onRemove }: EvidenceCardProps) {
  const where = locatorInWords(evidence.locator);
  const wholeFile = evidence.segment_ordinal === null;
  const { icon } = STANCE[evidence.stance];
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
          <Icon name={icon} size={15} />
          {stanceWord(evidence)}
        </p>
        {evidence.stale ? <StaleNote fromDraft={fromDraft} /> : null}
      </div>
      <div className="evidence-card__foot">
        <LeavingTextLink to={original} saving={saving}>
          {wholeFile ? 'Open the original' : `Open the original at ${where}`}
        </LeavingTextLink>
        <Button variant="quiet" size="sm" aria-disabled={busy} onClick={onRemove}>
          Remove link
        </Button>
      </div>
    </li>
  );
}
