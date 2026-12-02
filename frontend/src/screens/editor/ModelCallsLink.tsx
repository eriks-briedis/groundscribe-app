import type { ArticleRef } from '@/api/articles';
import { jobPlace } from '@/app/modelCallPlaces';

import { LeavingTextLink, type LeavingSaving } from './LeavingLink';

interface ModelCallsLinkProps {
  article: ArticleRef;
  /** The job whose calls are shown. */
  jobId: string;
  saving: LeavingSaving;
}

/** A small link from a run to the model calls it made, which waits for the article to be saved first. */
export function ModelCallsLink({ article, jobId, saving }: ModelCallsLinkProps) {
  return (
    <LeavingTextLink to={jobPlace(article, jobId)} saving={saving} className="model-calls-link">
      Show model calls
    </LeavingTextLink>
  );
}
