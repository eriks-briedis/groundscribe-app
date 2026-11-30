import { useEffect, useId, useRef, type RefObject } from 'react';

import type { Review, ReviewNote } from '@/api/review';
import { Button } from '@/ui/Button';
import { Spinner } from '@/ui/Spinner';

import { absoluteTime, relativeTime } from '../../shared/relativeTime';
import { MissingConnection } from '../claims/MissingConnection';
import { ModelCallsLink } from '../ModelCallsLink';

import { DecidedNotes } from './DecidedNotes';
import { VERDICT_SENTENCE } from './notes';
import { REVIEW_BLOCK_SENTENCE } from './reviewBlock';
import { ReviewNoteCard } from './ReviewNoteCard';
import type { ProjectReview } from './useProjectReview';

const WHAT_IT_IS =
  'Your model reads the article as an editor would: it says whether it is ready to publish, and gives notes on what to change. Nothing in your article changes. Each note you accept becomes a comment.';

const ACCEPT_ALL_NOTE = 'Each accepted note becomes a pending comment. Your text is not changed.';

/** Asking for a review, or why it cannot be asked for now. */
function Ask({ review, label }: { review: ProjectReview; label: string }) {
  const { blocked } = review;
  const reason = blocked === null || blocked === 'connection' ? null : REVIEW_BLOCK_SENTENCE[blocked];
  return (
    <div className="review-ask">
      <Button variant={review.review === null ? 'primary' : 'secondary'} size="sm" disabled={blocked !== null} onClick={review.openForm}>
        {label}
      </Button>
      {blocked === 'connection' ? <MissingConnection what="Reviewing" saving={review.saving} className="comments-panel__note" /> : null}
      {reason ? <p className="muted comments-panel__note">{reason}</p> : null}
    </div>
  );
}

/**
 * The way to the calls of one run of the review: the one that is going or that failed, or, with `writtenBy`, the one that wrote
 * the review shown. A run that was stopped wrote nothing and a review from before this page was opened has no job known, so
 * neither is named under a verdict.
 */
function JobCalls({ review, jobId }: { review: ProjectReview; jobId: string | null }) {
  if (jobId === null) return null;
  return (
    <p className="comments-panel__note">
      <ModelCallsLink projectId={review.projectId} jobId={jobId} saving={review.saving} />
    </p>
  );
}

/** While the model reads: that it does, with a way to stop it. */
function Running({ review }: { review: ProjectReview }) {
  const { run } = review;
  return (
    <div className="review-running">
      <div className="review-running__line">
        <Spinner label="Reviewing the article…" showLabel />
        <Button size="sm" variant="secondary" aria-disabled={run.stopping || undefined} onClick={() => void run.stop()}>
          Cancel
        </Button>
      </div>
      <p className="muted comments-panel__note">
        You can keep writing: the editor reads the article as it was saved. Nothing in your article changes.
      </p>
      <JobCalls review={review} jobId={run.jobId} />
    </div>
  );
}

/** What the editor made of the article: which round this is, whether it is ready, in a few sentences, and when it was written. */
function Verdict({ review, written, optionalOpen }: { review: Review; written: string; optionalOpen: boolean }) {
  const headingId = useId();
  return (
    <section className="review-verdict" aria-labelledby={headingId}>
      <div className="review-verdict__top">
        <h2 id={headingId} className="comments-panel__heading review-verdict__heading" tabIndex={-1}>
          The editor&rsquo;s verdict
        </h2>
        <span className="muted review-verdict__round">{`Round ${review.round}`}</span>
      </div>
      <p className={`review-verdict__sentence review-verdict__sentence--${review.verdict}`}>{VERDICT_SENTENCE[review.verdict]}</p>
      {review.verdict === 'ready' && optionalOpen ? <p className="muted comments-panel__note">The notes below are optional.</p> : null}
      <p className="review-verdict__summary">{review.summary}</p>
      <p className="muted comments-panel__note">
        <time dateTime={review.created_at} title={absoluteTime(review.created_at)}>
          {`Written ${written}.`}
        </time>
        {review.revision_ordinal === review.current_revision_ordinal ? '' : ' The article has changed since this review.'}
        {review.brief === null || review.brief === '' ? '' : ` Your line for the editor: ${review.brief}`}
      </p>
    </section>
  );
}

/** One group of open notes: those to settle before publishing, or the optional ones. */
function NoteGroup({ title, notes, review }: { title: string; notes: readonly ReviewNote[]; review: ProjectReview }) {
  const headingId = useId();
  if (notes.length === 0) return null;
  return (
    <section className="review-group" aria-labelledby={headingId}>
      <h3 id={headingId} className="review-group__heading">{`${title} (${notes.length})`}</h3>
      <ul className="review-list">
        {notes.map((note) => (
          <ReviewNoteCard key={note.id} note={note} review={review} />
        ))}
      </ul>
    </section>
  );
}

/**
 * Moves the keyboard to where it was when the writer decided on a note with it and the note left the list: to the next
 * note, or to the one that came back, or to the verdict. Only then: a review that replaces the notes while the writer
 * is typing in the article leaves the keyboard where it is.
 */
function useFocusAfterDecision(panel: RefObject<HTMLElement | null>, ids: readonly string[], takeRequest: () => string | null) {
  const known = useRef<readonly string[]>(ids);
  // The effect reads `ids` through `key`, which changes exactly when the notes do.
  const key = ids.join('\n');

  useEffect(() => {
    const before = known.current;
    known.current = ids;
    const root = panel.current;
    if (takeRequest() === null || !root || ids.length === before.length || root.contains(document.activeElement)) return;
    const next = ids.length > before.length ? ids.find((id) => !before.includes(id)) : ids[Math.min(before.findIndex((id) => !ids.includes(id)), ids.length - 1)];
    const target = next === undefined ? root.querySelector('.review-verdict__heading') : root.querySelector(`[data-note-id="${CSS.escape(next)}"] button`);
    if (target instanceof HTMLElement) target.focus();
  }, [key, panel]);
}

interface ReviewPanelProps {
  review: ProjectReview;
  /** Escape takes the focus back to the article. Left out where the panel is in a dialog, which closes on Escape itself. */
  returnsToArticle?: boolean;
}

/** The editorial review: asking for one, the verdict and the notes of the latest, and what has been decided. */
export function ReviewPanel({ review, returnsToArticle = false }: ReviewPanelProps) {
  const { run, decisions, open } = review;
  const panel = useRef<HTMLElement>(null);
  const notesHeadingId = useId();
  useFocusAfterDecision(
    panel,
    open.map(({ id }) => id),
    decisions.takeFocusRequest,
  );
  const problem = decisions.problem ?? (review.formOpen ? null : run.problem);
  const shown = run.running ? null : run.review;

  return (
    <section
      ref={panel}
      className="review-panel"
      aria-label="Notes from the editor"
      onKeyDown={returnsToArticle ? (event) => event.key === 'Escape' && !event.defaultPrevented && review.returnToArticle() : undefined}
    >
      <div className="review-panel__body">
        {problem !== null ? (
          <p className="failure comments-panel__problem" role="alert">
            {problem}
          </p>
        ) : null}
        {decisions.summary !== null ? (
          <p className="comments-panel__note" role="status">
            {decisions.summary}
          </p>
        ) : null}
        {run.running ? <Running review={review} /> : null}
        {!run.running && run.failure !== null ? (
          <>
            <p className="failure comments-panel__problem" role="alert">
              {run.failure}
            </p>
            <JobCalls review={review} jobId={run.jobId} />
          </>
        ) : null}
        {shown === null && !run.running ? (
          <>
            <p className="muted comments-panel__note">{WHAT_IT_IS}</p>
            <Ask review={review} label="Review article" />
          </>
        ) : null}
        {shown !== null ? (
          <>
            <Verdict review={shown} written={relativeTime(shown.created_at, Date.now())} optionalOpen={review.optionalNotes.length > 0} />
            {run.failure === null ? <JobCalls review={review} jobId={run.writtenBy} /> : null}
            <Ask review={review} label="Review again" />
            <section className="review-notes" aria-labelledby={notesHeadingId}>
              <h2 id={notesHeadingId} className="comments-panel__heading">
                {shown.notes.length === 0 ? 'No notes' : 'Notes'}
              </h2>
              {shown.notes.length === 0 ? <p className="muted comments-panel__note">The editor had nothing to change.</p> : null}
              {shown.notes.length > 0 && open.length === 0 ? <p className="muted comments-panel__note">Every note has been decided.</p> : null}
              <NoteGroup title={review.unweighed ? 'Notes to settle' : 'To settle before publishing'} notes={review.mustSettle} review={review} />
              <NoteGroup title="Optional" notes={review.optionalNotes} review={review} />
              <DecidedNotes review={review} />
            </section>
          </>
        ) : null}
      </div>
      {shown !== null && open.length > 0 ? (
        <footer className="review-footer">
          <Button variant="primary" aria-disabled={decisions.busy !== null || undefined} onClick={() => void decisions.acceptAll()}>
            {`Accept all (${open.length})`}
          </Button>
          <p className="muted review-footer__note">{ACCEPT_ALL_NOTE}</p>
        </footer>
      ) : null}
    </section>
  );
}
