/** Articles: the writings of a project, their documents and the revisions of each. */
import type { components } from '@contracts/api-types';

import { api, unwrap } from './client';

type Schemas = components['schemas'];

export type Article = Schemas['ArticleOut'];
/** An article as its project's list shows it: with its open comments and the state of its claims. */
export type ArticleSummary = Schemas['ArticleSummary'];
export type NewArticle = Schemas['CreateArticleRequest'];
export type Revision = Schemas['RevisionOut'];
export type RevisionDetail = Schemas['RevisionDetail'];
export type RevisionKind = Schemas['RevisionKind'];
export type RevisionDiff = Schemas['RevisionDiff'];
export type OpenedDocument = Schemas['OpenedDocument'];

/** A document as the server stores it: the editor's own JSON tree. */
export type StoredDocument = OpenedDocument['document'];

/** Which article: everything an article has lives under its project. */
export interface ArticleRef {
  projectId: string;
  articleId: string;
}

export const refOf = (article: Article): ArticleRef => ({ projectId: article.project_id, articleId: article.id });

export interface DocumentSave {
  document: StoredDocument;
  /** The `etag` of the document this one was edited from. */
  baseEtag: string;
  /** The person pressed save: the server keeps a revision of its own for it. */
  checkpoint?: boolean;
  /** Overwrite what was saved elsewhere; the text it replaces stays in the history. */
  force?: boolean;
}

/** The document changed since `baseEtag`; nothing was written. */
export interface Conflict {
  status: 'conflict';
  detail: string;
  currentEtag: string;
  currentRevision: Revision;
}

export type SaveOutcome =
  | { status: 'saved'; etag: string; revision: Revision; savedAt: string; article: Article }
  | Conflict;

export type RestoreOutcome =
  | { status: 'restored'; document: StoredDocument; etag: string; revision: Revision; article: Article }
  | Conflict;

/** The server's refusal of a save or restore that was based on an out-of-date document. */
function conflictFrom(result: { response: Response; error?: unknown }): Conflict | null {
  if (result.response.status !== 409) return null;
  const body = result.error as Schemas['SaveConflict'] | undefined;
  if (!body?.current_etag) return null;
  return {
    status: 'conflict',
    detail: body.detail,
    currentEtag: body.current_etag,
    currentRevision: body.current_revision,
  };
}

const at = (article: ArticleRef) => ({ params: { path: { project_id: article.projectId, article_id: article.articleId } } });
const atRevision = (article: ArticleRef, ordinal: number) => ({
  params: { path: { project_id: article.projectId, article_id: article.articleId, ordinal } },
});

/** The project's articles, the one whose text was saved last first. */
export async function listArticles(projectId: string): Promise<ArticleSummary[]> {
  const answer = unwrap(await api.GET('/projects/{project_id}/articles', { params: { path: { project_id: projectId } } }));
  return answer.articles;
}

/** With no document the server starts an empty one, and with no title it follows the document's first heading. */
export async function createArticle(projectId: string, article: NewArticle): Promise<Article> {
  return unwrap(await api.POST('/projects/{project_id}/articles', { params: { path: { project_id: projectId } }, body: article }));
}

/** From now on the title stays as given, whatever the document says. */
export async function renameArticle(article: ArticleRef, title: string): Promise<Article> {
  return unwrap(await api.PATCH('/projects/{project_id}/articles/{article_id}', { ...at(article), body: { title } }));
}

/** Deletes the article with its versions, claims and comments. The project's sources stay. */
export async function deleteArticle(article: ArticleRef): Promise<void> {
  unwrap(await api.DELETE('/projects/{project_id}/articles/{article_id}', at(article)));
}

/** A new article with this one's text, and none of its versions, claims or comments. */
export async function duplicateArticle(article: ArticleRef): Promise<Article> {
  return unwrap(await api.POST('/projects/{project_id}/articles/{article_id}/duplicate', at(article)));
}

export async function openDocument(article: ArticleRef): Promise<OpenedDocument> {
  return unwrap(await api.GET('/projects/{project_id}/articles/{article_id}/document', at(article)));
}

/** A refusal because the document changed elsewhere comes back as a result: the caller has to choose what happens next. */
export async function saveDocument(article: ArticleRef, save: DocumentSave): Promise<SaveOutcome> {
  const result = await api.PUT('/projects/{project_id}/articles/{article_id}/document', {
    ...at(article),
    body: {
      document: save.document,
      base_etag: save.baseEtag,
      checkpoint: save.checkpoint ?? false,
      force: save.force ?? false,
    },
  });
  const conflict = conflictFrom(result);
  if (conflict) return conflict;
  const saved = unwrap(result);
  return { status: 'saved', etag: saved.etag, revision: saved.revision, savedAt: saved.saved_at, article: saved.article };
}

/** Newest first, without documents. */
export async function listRevisions(article: ArticleRef): Promise<Revision[]> {
  return unwrap(await api.GET('/projects/{project_id}/articles/{article_id}/revisions', at(article)));
}

export async function getRevision(article: ArticleRef, ordinal: number): Promise<RevisionDetail> {
  return unwrap(await api.GET('/projects/{project_id}/articles/{article_id}/revisions/{ordinal}', atRevision(article, ordinal)));
}

/** `null` clears the name. */
export async function nameRevision(article: ArticleRef, ordinal: number, name: string | null): Promise<Revision> {
  return unwrap(
    await api.PATCH('/projects/{project_id}/articles/{article_id}/revisions/{ordinal}', { ...atRevision(article, ordinal), body: { name } }),
  );
}

/** Makes the revision's document current again as a new revision; history is only added to. */
export async function restoreRevision(
  article: ArticleRef,
  ordinal: number,
  baseEtag: string,
  force = false,
): Promise<RestoreOutcome> {
  const result = await api.POST('/projects/{project_id}/articles/{article_id}/revisions/{ordinal}/restore', {
    ...atRevision(article, ordinal),
    body: { base_etag: baseEtag, force },
  });
  const conflict = conflictFrom(result);
  if (conflict) return conflict;
  const restored = unwrap(result);
  return {
    status: 'restored',
    document: restored.document,
    etag: restored.etag,
    revision: restored.revision,
    article: restored.article,
  };
}

/** What changed from the revision to `against`: another ordinal, or the current one. */
export async function diffRevision(
  article: ArticleRef,
  ordinal: number,
  against: number | 'head' = 'head',
): Promise<RevisionDiff> {
  return unwrap(
    await api.GET('/projects/{project_id}/articles/{article_id}/revisions/{ordinal}/diff', {
      params: { path: atRevision(article, ordinal).params.path, query: { against } },
    }),
  );
}
