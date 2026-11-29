import type { ProjectSources } from '../sources/useProjectSources';

import { CheckStatus } from './claims/CheckStatus';
import { ClaimsRail } from './claims/ClaimsRail';
import type { ProjectClaimsState } from './claims/useProjectClaims';
import { SourcesRail } from './SourcesRail';

interface EditorRailProps {
  projectId: string;
  claims: ProjectClaimsState;
  sources: ProjectSources;
}

/** The claims by state, the sources, and at the bottom where checking stands. */
export function EditorRail({ projectId, claims, sources }: EditorRailProps) {
  return (
    <>
      <ClaimsRail claims={claims} />
      <SourcesRail projectId={projectId} sources={sources} saving={claims.saving} />
      <CheckStatus claims={claims} />
    </>
  );
}
