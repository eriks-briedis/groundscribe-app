import { useState } from 'react';

import type { ArticleRef } from '@/api/articles';
import { ApiError } from '@/api/client';
import { startDraft, type DraftBrief } from '@/api/draft';
import { buildPath, navigateFromHere } from '@/app/router';

import { forgetUnsentBrief } from './briefMemory';

interface StartingDraft {
  /** Sends the brief. Goes to the editor when the draft has started; throws the refusals that belong beside a field. */
  send: (brief: DraftBrief) => Promise<void>;
  /** The server said drafting needs a model connection. */
  noConnection: boolean;
  /** When drafts were asked to slow down until (milliseconds since the epoch), and the server's sentence about it. */
  wait: { until: number; detail: string } | null;
  /** The server's sentence for a choice of sources it would not take. */
  sourcesProblem: string | null;
}

/** Sending a brief, and what the server may answer that is not a draft being started. */
export function useStartDraft(article: ArticleRef): StartingDraft {
  const [noConnection, setNoConnection] = useState(false);
  const [wait, setWait] = useState<StartingDraft['wait']>(null);
  const [sourcesProblem, setSourcesProblem] = useState<string | null>(null);

  const send = async (brief: DraftBrief) => {
    const navigateLater = navigateFromHere();
    setNoConnection(false);
    setSourcesProblem(null);
    let outcome;
    try {
      outcome = await startDraft(article, brief);
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 422 && failure.field === 'source_ids') {
        setSourcesProblem(failure.detail);
        return;
      }
      throw failure;
    }
    if (outcome.status === 'no_connection') setNoConnection(true);
    else if (outcome.status === 'wait') setWait({ until: Date.now() + outcome.retryAfter * 1000, detail: outcome.detail });
    else {
      forgetUnsentBrief(article.articleId);
      // Replaced, so that Back from the editor does not send the brief again.
      navigateLater(buildPath('/projects/:projectId/articles/:articleId/editor', { ...article }), { replace: true });
    }
  };

  return { send, noConnection, wait, sourcesProblem };
}
