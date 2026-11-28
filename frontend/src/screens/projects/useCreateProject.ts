import { useRef, useState } from 'react';

import { ApiError } from '@/api/client';
import { createProject } from '@/api/projects';
import { buildPath, navigate } from '@/app/router';

export interface ProjectCreation {
  /** Starts an empty project and opens it. A second call while one is running does nothing. */
  create: () => Promise<void>;
  busy: boolean;
  /** Why no project was made, until the next attempt. */
  problem: string | null;
}

/** Starting takes one click, so there is no form: the project exists before its title does. */
export function useCreateProject(): ProjectCreation {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  // State lags a render behind a click; the ref is what stops a double click.
  const running = useRef(false);

  const create = async () => {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setProblem(null);
    try {
      const created = await createProject({});
      navigate(buildPath('/projects/:projectId/editor', { projectId: created.id }));
    } catch (failure) {
      setProblem(failure instanceof ApiError ? failure.detail : String(failure));
      running.current = false;
      setBusy(false);
    }
  };

  return { create, busy, problem };
}
