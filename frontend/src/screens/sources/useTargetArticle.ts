import { useRef, useState } from 'react';

import { listArticles, refOf, type ArticleRef, type ArticleSummary } from '@/api/articles';

/** The article some work is for: one of the project's, or one still to be made. */
export type TargetArticle = { kind: 'existing'; article: ArticleRef; title: string } | { kind: 'new' };

export interface ArticleTarget {
  /**
   * Settles which article the work is for, at the moment the writer asks for it: the project's only article
   * without asking, a new one when it has none, else the one the writer picks from the list this puts up.
   * `null` when the writer gave up.
   */
  choose: () => Promise<TargetArticle | null>;
  /** The articles to pick from, newest first, while the writer is asked; `null` otherwise. */
  choosing: readonly ArticleSummary[] | null;
  pick: (article: ArticleSummary) => void;
  pickNew: () => void;
  /** The writer gave up. */
  cancel: () => void;
}

const existing = (article: ArticleSummary): TargetArticle => ({ kind: 'existing', article: refOf(article), title: article.title });
const NEW: TargetArticle = { kind: 'new' };

/** Which article of a project the work started from its Sources screen goes to. */
export function useTargetArticle(projectId: string): ArticleTarget {
  const [choosing, setChoosing] = useState<readonly ArticleSummary[] | null>(null);
  const answer = useRef<((target: TargetArticle | null) => void) | null>(null);

  const settle = (target: TargetArticle | null) => {
    answer.current?.(target);
    answer.current = null;
    setChoosing(null);
  };

  const choose = async () => {
    const articles = await listArticles(projectId);
    const [only] = articles;
    if (only === undefined) return NEW;
    if (articles.length === 1) return existing(only);
    return new Promise<TargetArticle | null>((resolve) => {
      answer.current = resolve;
      setChoosing(articles);
    });
  };

  return { choose, choosing, pick: (article) => settle(existing(article)), pickNew: () => settle(NEW), cancel: () => settle(null) };
}
