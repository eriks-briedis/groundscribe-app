import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';

import type { ArticleRevision } from './useArticleRevision';
import { BEFORE_REVISION } from './useRevisionUse';

/** Over the article: a revision that is ready to review, or that was just used and can still be undone, or that the server was not told about. */
export function RevisionBanner({ revision }: { revision: ArticleRevision }) {
  const { ready, decisions } = revision;
  const { used, unsent, problem } = decisions;

  return (
    <>
      {unsent !== null ? (
        <Banner
          tone="error"
          title="Not saved."
          className="draft-banner"
          actions={
            <Button variant="primary" size="sm" aria-disabled={decisions.busy || undefined} onClick={() => void decisions.resend()}>
              Try again
            </Button>
          }
        >
          {`Your article was revised, but the server could not be told. ${unsent}`}
        </Banner>
      ) : null}
      {used !== null ? (
        <Banner
          tone="info"
          title="The article was revised."
          className="draft-banner"
          actions={
            <Button variant="secondary" size="sm" onClick={decisions.undo}>
              Undo
            </Button>
          }
          onDismiss={decisions.dismissUsed}
        >
          {`The earlier text is kept as the version "${BEFORE_REVISION}".`}
        </Banner>
      ) : null}
      {ready !== null && !decisions.reviewing ? (
        <Banner
          tone="info"
          title="A revision of the article is ready."
          className="draft-banner"
          actions={
            <Button variant="primary" size="sm" onClick={decisions.review}>
              Review the revision
            </Button>
          }
        >
          Your article is not changed until you use it.
        </Banner>
      ) : null}
      {problem !== null && !decisions.reviewing ? (
        <Banner tone="error" className="draft-banner">
          {problem}
        </Banner>
      ) : null}
    </>
  );
}
