import { useState } from 'react';

import { ApiError } from '@/api/client';
import { openDocument, saveDocument, type StoredDocument } from '@/api/projects';
import { getSourceText, type Source } from '@/api/sources';
import { buildPath, navigate } from '@/app/router';
import { markdownToDocument } from '@/editor';

import { isEmptyArticle } from './emptyArticle';

/** A draft that is waiting for the writer to agree that it replaces the article. */
interface Replacement {
  document: StoredDocument;
  /** The article's etag when it was looked at, so that a change since is a conflict and not an overwrite. */
  etag: string;
}

interface ArticleFromDraft {
  /** Opens the draft as the article, or asks first when the article has words. */
  start: (source: Source) => Promise<void>;
  /** True while the writer is asked whether the draft replaces the article. */
  asking: boolean;
  confirm: () => Promise<void>;
  cancel: () => void;
  /** Why nothing happened, until the next attempt. */
  problem: string | null;
}

const describeProblem = (failure: unknown) => (failure instanceof ApiError ? failure.detail : String(failure));

/** The existing draft a writer brought, made the article. The text it replaces stays in the version history. */
export function useArticleFromDraft(projectId: string): ArticleFromDraft {
  const [replacement, setReplacement] = useState<Replacement | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  /** Saves as a kept version and opens the editor; a save refused as a conflict says the server's sentence and does nothing else. */
  const save = async ({ document, etag }: Replacement) => {
    const outcome = await saveDocument(projectId, { document, baseEtag: etag, checkpoint: true });
    if (outcome.status === 'conflict') throw new ApiError(409, outcome.detail);
    navigate(buildPath('/projects/:projectId/editor', { projectId }));
  };

  const start = async (source: Source) => {
    setProblem(null);
    try {
      const [text, article] = await Promise.all([
        getSourceText(projectId, source.id, source.revision.ordinal),
        openDocument(projectId),
      ]);
      const draft = { document: markdownToDocument(text.text) as unknown as StoredDocument, etag: article.etag };
      if (isEmptyArticle(article.document)) await save(draft);
      else setReplacement(draft);
    } catch (failure) {
      setProblem(describeProblem(failure));
    }
  };

  return {
    start,
    asking: replacement !== null,
    confirm: async () => {
      if (replacement) await save(replacement);
    },
    cancel: () => setReplacement(null),
    problem,
  };
}
