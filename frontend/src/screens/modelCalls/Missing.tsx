import type { TraceScope } from '@/api/traces';
import { listPlace } from '@/app/modelCallPlaces';
import { Link } from '@/app/router';

import { useKeptArticle } from './useKeptArticle';

/** An operation or a call that is not there, in the server's words: it does not exist, or it is not the person's. */
export function Missing({ scope, sentence }: { scope: TraceScope; sentence: string | null }) {
  const articleId = useKeptArticle(scope);
  return (
    <div className="trace-empty">
      <h1 className="page-title">{sentence ?? 'Not found.'}</h1>
      <p className="muted">
        It may have been deleted. <Link to={listPlace(scope, articleId)}>Back to the model calls</Link>
      </p>
    </div>
  );
}
