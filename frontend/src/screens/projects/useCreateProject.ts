import { useRef, useState } from 'react';

import { ApiError } from '@/api/client';
import { createProject } from '@/api/projects';
import { buildPath, navigate } from '@/app/router';

import { stash } from '../sources/pendingUploads';

import { titleFromFile } from './titleFromFile';

export interface ProjectCreation {
  /** Starts an empty project and opens the editor of its first article. A second call while one is running does nothing. */
  create: () => Promise<void>;
  /** Starts a project named after the first file, and opens its Sources screen, which sends the files. */
  createFromFiles: (files: readonly File[]) => Promise<void>;
  busy: boolean;
  /** Why no project was made, until the next attempt. */
  problem: string | null;
}

/** Starting takes one click, so there is no form: the project and its first article exist before their titles do. */
export function useCreateProject(): ProjectCreation {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  // State lags a render behind a click; the ref is what stops a double click.
  const running = useRef(false);

  const begin = async (files: readonly File[]) => {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setProblem(null);
    try {
      const title = titleFromFile(files[0]?.name ?? '');
      const created = await createProject(title ? { title } : {});
      if (files.length === 0) {
        navigate(buildPath('/projects/:projectId/articles/:articleId/editor', { projectId: created.id, articleId: created.article.id }));
      } else {
        // The files cannot travel in the address; the screen that opens takes them from here.
        stash(created.id, files);
        navigate(buildPath('/projects/:projectId/sources', { projectId: created.id }));
      }
    } catch (failure) {
      setProblem(failure instanceof ApiError ? failure.detail : String(failure));
      running.current = false;
      setBusy(false);
    }
  };

  return {
    create: () => begin([]),
    createFromFiles: (files) => (files.length > 0 ? begin(files) : Promise.resolve()),
    busy,
    problem,
  };
}
