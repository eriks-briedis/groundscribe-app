import { useRef, useState } from 'react';

import { createArticle } from '@/api/articles';
import { ApiError } from '@/api/client';
import { buildPath, navigate } from '@/app/router';

export interface ArticleCreation {
  /** Starts an empty article and opens its editor. A second call while one is running does nothing. */
  create: () => Promise<void>;
  busy: boolean;
  /** Why no article was made, until the next attempt. */
  problem: string | null;
}

/** Starting takes one click, so there is no form: the article exists before its title does. `goTo` opens it; a screen that must finish something first says how. */
export function useCreateArticle(projectId: string, goTo: (to: string) => void = navigate): ArticleCreation {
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
      const created = await createArticle(projectId, {});
      goTo(buildPath('/projects/:projectId/articles/:articleId/editor', { projectId, articleId: created.id }));
    } catch (failure) {
      setProblem(failure instanceof ApiError ? failure.detail : String(failure));
    } finally {
      running.current = false;
      setBusy(false);
    }
  };

  return { create, busy, problem };
}
