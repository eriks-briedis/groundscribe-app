import type { ArticleRef } from '@/api/articles';

import { forgetUnsentBrief } from '../draft/briefMemory';

import { forgetHandledDraft } from './drafting/handledDraft';
import { forgetArticle, forgetProject } from './lastArticle';
import { discardBackups } from './localBackup';

function forgetKept(userId: string, articleId: string): void {
  discardBackups(userId, articleId);
  forgetHandledDraft(articleId);
  forgetUnsentBrief(articleId);
}

/** Removes what this browser kept for an article that was deleted: where it was last open, its safety copies, the draft it was offered and the brief that was typed. */
export function forgetDeletedArticle(userId: string, article: ArticleRef): void {
  forgetArticle(article);
  forgetKept(userId, article.articleId);
}

/** The same for a project that was deleted, with the articles it had. */
export function forgetDeletedProject(userId: string, projectId: string, articleIds: readonly string[]): void {
  forgetProject(projectId);
  for (const articleId of articleIds) forgetKept(userId, articleId);
}
