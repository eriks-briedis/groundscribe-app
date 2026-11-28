import { Redirect, buildPath } from '@/app/router';

import { lastProject } from './lastProject';

/** The start address: straight back into the article the person was last writing, or the list of projects. */
export function OpenLastProject() {
  const projectId = lastProject();
  const target = projectId === null ? '/projects' : buildPath('/projects/:projectId/editor', { projectId });
  return <Redirect to={target} />;
}
