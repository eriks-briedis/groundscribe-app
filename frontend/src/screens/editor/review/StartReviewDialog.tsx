import { useId, useState } from 'react';

import { BRIEF_LIMIT } from '@/api/review';
import { Button } from '@/ui/Button';
import { Checkbox } from '@/ui/Checkbox';
import { Dialog } from '@/ui/Dialog';
import { TextField } from '@/ui/TextField';

import { countdownText, useCountdown } from '../../auth/useCountdown';
import { MissingConnection } from '../claims/MissingConnection';

import { REVIEW_BLOCK_SENTENCE } from './reviewBlock';
import type { ArticleReview } from './useArticleReview';

const SENT = 'Sends the article and this line to your model endpoint. Nothing changes in the article.';
const SENT_WITH_ROUNDS = 'Sends the article, this line and the notes of earlier rounds with what you decided about them to your model endpoint. Nothing changes in the article.';
const TOLD = 'The editor is told what it noted before and what you did with it, so that it does not raise the same things again.';
const STARTS_OVER = 'The earlier rounds are replaced when the new review is done, and this one is round 1 again. The comments you made from them stay.';

/** An example, and no more than that: it shows the kind of line the editor can be given. */
const PLACEHOLDER = 'For engineers. Be strict about length.';

/** The one line the writer can give the editor, and what is sent, before a review is started. */
export function StartReviewDialog({ review }: { review: ArticleReview }) {
  const { run, blocked } = review;
  const formId = useId();
  // What the writer typed; nothing until they type, so that the line that is kept is what shows, and is what is used.
  const [typed, setTyped] = useState<string | null>(null);
  const [startOver, setStartOver] = useState(false);
  // From the second round on, the editor is told of the rounds before.
  const again = review.review !== null;
  const wait = useCountdown(run.waitUntil);
  const [sending, setSending] = useState(false);

  const submit = async () => {
    if (blocked !== null || sending || wait > 0) return;
    setSending(true);
    try {
      await review.begin(typed, again && startOver);
    } finally {
      setSending(false);
    }
  };

  return (
    <Dialog
      open
      onClose={review.closeForm}
      title="Review the article"
      width={520}
      footer={
        <>
          <Button variant="secondary" onClick={review.closeForm}>
            Cancel
          </Button>
          <Button type="submit" form={formId} variant="primary" disabled={blocked !== null} aria-disabled={sending || wait > 0 || undefined}>
            Start review
          </Button>
        </>
      }
    >
      <form
        id={formId}
        className="review-form"
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        <TextField
          label="A line for your editor"
          optional
          hint="It is kept for the next review. Leave it empty to give none."
          placeholder={PLACEHOLDER}
          value={typed ?? run.brief}
          maxLength={BRIEF_LIMIT}
          autoFocus
          onChange={(event) => setTyped(event.target.value)}
        />
        <p className="muted review-form__note">{again && !startOver ? SENT_WITH_ROUNDS : SENT}</p>
        {again ? (
          <>
            <p className="muted review-form__note">{TOLD}</p>
            <Checkbox label="Start over, without the earlier rounds" description={startOver ? STARTS_OVER : undefined} checked={startOver} onChange={(event) => setStartOver(event.target.checked)} />
          </>
        ) : null}
        {blocked === 'connection' ? <MissingConnection what="Reviewing" saving={review.saving} className="review-form__note" /> : null}
        {blocked !== null && blocked !== 'connection' ? <p className="review-form__note">{REVIEW_BLOCK_SENTENCE[blocked]}</p> : null}
        {run.problem !== null ? (
          <p className="failure review-form__note" role="alert">
            {run.problem}
          </p>
        ) : null}
        {wait > 0 ? (
          <p className="muted review-form__note" role="timer">
            {`Try again in ${countdownText(wait)}`}
          </p>
        ) : null}
      </form>
    </Dialog>
  );
}
