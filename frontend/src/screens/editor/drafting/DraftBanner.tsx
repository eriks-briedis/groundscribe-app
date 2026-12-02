import type { ArticleRef } from '@/api/articles';
import { buildPath } from '@/app/router';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';

import type { LeavingSaving } from '../LeavingLink';
import { ModelCallsLink } from '../ModelCallsLink';

import { DraftWriting } from './DraftWriting';
import type { DraftNotice, ArticleDraft } from './useDraft';

import './drafting.css';


const PLACED: Record<'empty' | 'replaced' | 'added', string> = {
  empty: 'Undo brings back the empty page.',
  replaced: 'Undo brings back your earlier text, which is also in Versions.',
  added: 'Undo takes it out again.',
};

const placedTitle = (how: 'empty' | 'replaced' | 'added') => (how === 'added' ? 'Draft added below.' : 'Draft inserted.');

function Notice({ draft, notice, article, saving }: { draft: ArticleDraft; notice: DraftNotice; article: ArticleRef; saving: LeavingSaving }) {
  if (notice.kind === 'failed') {
    return (
      <Banner
        tone="error"
        title="No draft was written."
        className="draft-banner"
        actions={
          <Button variant="secondary" size="sm" href={buildPath('/projects/:projectId/articles/:articleId/draft', { ...article })}>
            Try again
          </Button>
        }
        onDismiss={draft.dismiss}
      >
        {notice.message}
        <ModelCallsLink article={article} jobId={notice.jobId} saving={saving} />
      </Banner>
    );
  }
  if (notice.kind === 'placed') {
    return (
      <Banner tone="info" title={placedTitle(notice.how)} className="draft-banner" onDismiss={draft.dismiss}>
        {`${notice.words} words. ${PLACED[notice.how]}`}
        <ModelCallsLink article={article} jobId={notice.jobId} saving={saving} />
      </Banner>
    );
  }
  return (
    <Banner
      tone="info"
      title={`The draft is ready (${notice.words} words).`}
      className="draft-banner"
      actions={
        <>
          <Button variant="primary" size="sm" disabled={draft.placing} onClick={() => void draft.replace()}>
            Replace the article
          </Button>
          <Button variant="secondary" size="sm" disabled={draft.placing} onClick={() => void draft.addBelow()}>
            Add it below
          </Button>
          <Button variant="quiet" size="sm" disabled={draft.placing} onClick={draft.discard}>
            Discard
          </Button>
        </>
      }
    >
      Your article is not changed until you choose.
      <ModelCallsLink article={article} jobId={notice.jobId} saving={saving} />
    </Banner>
  );
}

/** Above the article: the draft being written, or what became of it. */
export function DraftBanner({ draft, article, saving }: { draft: ArticleDraft; article: ArticleRef; saving: LeavingSaving }) {
  return (
    <>
      {draft.running ? <DraftWriting draft={draft} /> : null}
      {draft.notice ? <Notice draft={draft} notice={draft.notice} article={article} saving={saving} /> : null}
    </>
  );
}
