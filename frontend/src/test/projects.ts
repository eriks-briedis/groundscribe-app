/** Projects, articles, revisions and documents as the backend answers with them. */
import type { Article, ArticleRef, ArticleSummary, Revision, StoredDocument } from '@/api/articles';
import type { Project } from '@/api/projects';

const MOMENT = '2026-03-01T10:00:00Z';

/** The article the screen tests open: `a-1` of project `p-1`. */
export const ARTICLE: ArticleRef = { projectId: 'p-1', articleId: 'a-1' };

export function project(overrides: Partial<Project> = {}): Project {
  return {
    id: 'p-1',
    title: 'Retrieval evaluation',
    created_at: MOMENT,
    updated_at: MOMENT,
    article_count: 1,
    source_count: 0,
    ...overrides,
  };
}

/** An article of project `p-1`, as a save or an opening answers with it. */
export function articleOut(overrides: Partial<Article> = {}): Article {
  return {
    id: 'a-1',
    project_id: 'p-1',
    title: 'Notes on a failed retrieval eval',
    title_is_custom: false,
    created_at: MOMENT,
    updated_at: MOMENT,
    revision_ordinal: 18,
    word_count: 1240,
    findings: { contradicted: 0, unsupported: 0, needs_rechecking: 0 },
    ...overrides,
  };
}

/** An article as the project's list answers with it. */
export function articleSummary(overrides: Partial<ArticleSummary> = {}): ArticleSummary {
  return {
    ...articleOut(),
    open_comment_count: 0,
    claim_summary: { unchecked: 0, evidence_linked: 0, needs_rechecking: 0, unsupported: 0, contradicted: 0, resolved: 0 },
    ...overrides,
  };
}

export function revision(ordinal: number, overrides: Partial<Revision> = {}): Revision {
  return {
    ordinal,
    kind: 'autosave',
    name: null,
    summary: null,
    word_count: 0,
    created_at: MOMENT,
    updated_at: MOMENT,
    is_head: true,
    ...overrides,
  };
}

/** A document of one heading and one paragraph. */
export function article(heading: string, text: string): StoredDocument {
  return {
    type: 'doc',
    content: [
      { type: 'heading', attrs: { id: 'h-1', level: 1 }, content: [{ type: 'text', text: heading }] },
      { type: 'paragraph', attrs: { id: 'p-1' }, content: [{ type: 'text', text }] },
    ],
  };
}

/** What the server says when a save is refused because of a link address, as a sentence for the writer. */
export const REFUSED_LINK =
  'The article contains a link that cannot be saved: an address must start with http://, https:// or mailto: and have no spaces or control characters (doc.content[3].content[0]).';
