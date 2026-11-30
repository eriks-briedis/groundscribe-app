import { Button } from '@/ui/Button';

import { MissingConnection } from '../claims/MissingConnection';
import type { ProjectComments } from '../comments/useProjectComments';

import { NoteComposer } from './NoteComposer';
import { NoteList } from './NoteList';
import { RevisionStatus } from './RevisionStatus';
import type { RevisionBlock } from './useArticleRevision';

const EXPLANATION =
  'Revising sends your notes, the article as last saved and your sources to your model endpoint, and gets a rewrite of the whole article back. Nothing in your article changes until you use the revision.';

const WHY_NOT: Partial<Record<RevisionBlock, string>> = {
  waiting: 'A revision is waiting for you. Use it or discard it before asking for another.',
  edits: 'Edits are being written for your comments. Revise the article when they are done.',
  draft: 'A draft is being written. Revise the article when it is done.',
  reviewing: 'The article is being reviewed. Revise it when that is done.',
};

const notesCount = (count: number) => (count === 0 ? '' : ` (${count} ${count === 1 ? 'note' : 'notes'})`);

/** Notes on the structure, the voice or the style of the whole article, and the one revision that answers them. */
export function WholeArticle({ comments }: { comments: ProjectComments }) {
  const { revision, notes } = comments;
  const { decisions, ready, blocked } = revision;
  const newestNote = notes.notes.reduce<string | null>((newest, { updated_at: at }) => (newest === null || at > newest ? at : newest), null);
  const reason = blocked === null ? undefined : WHY_NOT[blocked];

  return (
    <section className="whole-article" aria-labelledby="whole-article-heading">
      <h2 id="whole-article-heading" className="comments-panel__heading">
        Whole article
      </h2>
      <p className="muted comments-panel__note">{EXPLANATION}</p>
      <NoteList comments={comments} />
      <NoteComposer notes={notes} />
      {notes.notes.length > 0 ? (
        <div className="whole-article__revise">
          {ready ? (
            <div className="whole-article__ready">
              <p className="comment-card__line">A revision of the article is ready. Nothing in your article has changed yet.</p>
              <Button variant="primary" size="sm" onClick={decisions.review}>
                Review the revision
              </Button>
            </div>
          ) : null}
          <Button
            variant={ready ? 'secondary' : 'primary'}
            disabled={blocked === 'connection'}
            aria-disabled={(blocked !== null && blocked !== 'connection') || undefined}
            onClick={() => void revision.revise()}
          >
            {`Revise the article${notesCount(revision.pending.length)}`}
          </Button>
          {blocked === 'connection' ? <MissingConnection what="Revising" saving={comments.saving} className="comments-footer__note" /> : null}
          {reason ? <p className="muted comments-panel__note">{reason}</p> : null}
        </div>
      ) : null}
      <RevisionStatus revision={revision} newestNote={newestNote} projectId={comments.projectId} saving={comments.saving} />
    </section>
  );
}
