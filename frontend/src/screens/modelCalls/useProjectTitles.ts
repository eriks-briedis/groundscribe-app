import { useEffect, useState } from 'react';

import { listProjects } from '@/api/projects';

/** The titles of the person's projects by id, or `null` until they are read and for good if they cannot be: the list is still readable without them. */
export function useProjectTitles(enabled: boolean): ReadonlyMap<string, string> | null {
  const [titles, setTitles] = useState<ReadonlyMap<string, string> | null>(null);

  useEffect(() => {
    if (!enabled) return undefined;
    let current = true;
    listProjects().then(
      (projects) => {
        if (current) setTitles(new Map(projects.map((project) => [project.id, project.title])));
      },
      () => undefined,
    );
    return () => {
      current = false;
    };
  }, [enabled]);

  return titles;
}
