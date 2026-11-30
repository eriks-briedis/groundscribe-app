import { jobPlace } from '../modelCalls/places';

import { LeavingTextLink, type LeavingSaving } from './LeavingLink';

interface ModelCallsLinkProps {
  projectId: string;
  /** The job whose calls are shown. */
  jobId: string;
  saving: LeavingSaving;
}

/** A small link from a run to the model calls it made, which waits for the article to be saved first. */
export function ModelCallsLink({ projectId, jobId, saving }: ModelCallsLinkProps) {
  return (
    <LeavingTextLink to={jobPlace(projectId, jobId)} saving={saving} className="model-calls-link">
      Show model calls
    </LeavingTextLink>
  );
}
