import type { Article, ArticleRef } from '@/api/articles';
import { buildPath, Link } from '@/app/router';
import { ClaimBadge } from '@/ui/Badge';

/** What is still open in the revision, for information only: it never stands between the writer and the file. */
export function OpenItems({ article, findings }: { article: ArticleRef; findings: Article['findings'] }) {
  const { contradicted, unsupported, needs_rechecking: recheck } = findings;
  if (contradicted + unsupported + recheck === 0) return null;

  return (
    <section className="open-items" aria-labelledby="open-items-heading">
      <div className="open-items__head">
        <h2 id="open-items-heading">Open items in this revision</h2>
        <span className="muted">For your information. Export is not blocked.</span>
      </div>
      <ul>
        {contradicted > 0 ? (
          <li>
            <ClaimBadge state="contradicted">
              <strong>{contradicted} contradicted.</strong>
            </ClaimBadge>
          </li>
        ) : null}
        {unsupported > 0 ? (
          <li>
            <ClaimBadge state="unsupported">
              <strong>{unsupported} not supported by the supplied sources.</strong>
            </ClaimBadge>
          </li>
        ) : null}
        {recheck > 0 ? (
          <li>
            <ClaimBadge state="recheck">
              <strong>{recheck === 1 ? '1 needs rechecking.' : `${recheck} need rechecking.`}</strong>
            </ClaimBadge>
          </li>
        ) : null}
      </ul>
      <Link to={buildPath('/projects/:projectId/articles/:articleId/editor', { ...article })}>Review in the editor</Link>
    </section>
  );
}
