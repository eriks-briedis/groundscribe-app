import type { TraceScope } from '@/api/traces';
import { Link } from '@/app/router';

import { listPlace } from './places';

/** An operation or a call that is not there, in the server's words: it does not exist, or it is not the person's. */
export function Missing({ scope, sentence }: { scope: TraceScope; sentence: string | null }) {
  return (
    <div className="trace-empty">
      <h1 className="page-title">{sentence ?? 'Not found.'}</h1>
      <p className="muted">
        It may have been deleted. <Link to={listPlace(scope)}>Back to the model calls</Link>
      </p>
    </div>
  );
}
