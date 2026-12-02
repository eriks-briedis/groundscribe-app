import type { ArticleRef } from '@/api/articles';
import { buildPath } from '@/app/router';

import { LeavingTextLink, type LeavingSaving } from '../LeavingLink';

interface EmptyArticleHintProps {
  article: ArticleRef;
  saving: LeavingSaving;
}

/** Under the first line of an article that has no text yet: the way to a draft, in one quiet line. */
export function EmptyArticleHint({ article, saving }: EmptyArticleHintProps) {
  return (
    <p className="empty-hint">
      Or have one written:{' '}
      <LeavingTextLink to={buildPath('/projects/:projectId/articles/:articleId/draft', { ...article })} saving={saving}>
        draft from pointers
      </LeavingTextLink>
      .
    </p>
  );
}
