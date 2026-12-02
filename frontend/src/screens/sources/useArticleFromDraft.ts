import { useRef, useState } from 'react';

import { createArticle, openDocument, saveDocument, type ArticleRef, type StoredDocument } from '@/api/articles';
import { ApiError } from '@/api/client';
import { getSourceText, type Source } from '@/api/sources';
import { buildPath, navigate } from '@/app/router';
import { markdownToDocument } from '@/editor';

import { isEmptyArticle } from './emptyArticle';
import type { ArticleTarget } from './useTargetArticle';

/** A draft that is waiting for the writer to agree that it replaces an article. */
interface Replacement {
  article: ArticleRef;
  title: string;
  document: StoredDocument;
  /** The article's etag when it was looked at, so that a change since is a conflict and not an overwrite. */
  etag: string;
}

interface ArticleFromDraft {
  /** Opens the draft as an article: the one the writer chooses, or a new one; and asks first when the chosen one has words. A second call while one is running does nothing. */
  start: (source: Source) => Promise<void>;
  /** The article the writer is asked about replacing with the draft; `null` otherwise. */
  asking: { title: string } | null;
  confirm: () => Promise<void>;
  /** Makes a new article of the draft instead of replacing the one asked about. */
  confirmNew: () => Promise<void>;
  cancel: () => void;
  /** Why nothing happened, until the next attempt. */
  problem: string | null;
}

const describeProblem = (failure: unknown) => (failure instanceof ApiError ? failure.detail : String(failure));

/** The existing draft a writer brought, made an article. The text it replaces stays in the version history. */
export function useArticleFromDraft(projectId: string, target: Pick<ArticleTarget, 'choose'>): ArticleFromDraft {
  const [replacement, setReplacement] = useState<Replacement | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  // State lags a render behind a click; the ref is what stops a double click from making two articles.
  const running = useRef(false);

  /** Saves as a kept version and opens the editor; a save refused as a conflict says the server's sentence and does nothing else. */
  const save = async ({ article, document, etag }: Replacement) => {
    const outcome = await saveDocument(article, { document, baseEtag: etag, checkpoint: true });
    if (outcome.status === 'conflict') throw new ApiError(409, outcome.detail);
    navigate(buildPath('/projects/:projectId/articles/:articleId/editor', { ...article }));
  };

  const openNew = async (document: StoredDocument) => {
    const made = await createArticle(projectId, { document });
    navigate(buildPath('/projects/:projectId/articles/:articleId/editor', { projectId, articleId: made.id }));
  };

  const start = async (source: Source) => {
    if (running.current) return;
    running.current = true;
    setProblem(null);
    try {
      const chosen = await target.choose();
      if (chosen === null) return;
      const text = await getSourceText(projectId, source.id, source.revision.ordinal);
      const document = markdownToDocument(text.text) as unknown as StoredDocument;
      if (chosen.kind === 'new') {
        await openNew(document);
        return;
      }
      const opened = await openDocument(chosen.article);
      const draft = { article: chosen.article, title: chosen.title, document, etag: opened.etag };
      if (isEmptyArticle(opened.document)) await save(draft);
      else setReplacement(draft);
    } catch (failure) {
      setProblem(describeProblem(failure));
    } finally {
      running.current = false;
    }
  };

  return {
    start,
    asking: replacement === null ? null : { title: replacement.title },
    confirm: async () => {
      if (replacement) await save(replacement);
    },
    confirmNew: async () => {
      if (replacement) await openNew(replacement.document);
    },
    cancel: () => setReplacement(null),
    problem,
  };
}
