import { useEffect, useRef, useState } from 'react';

import type { ArticleSummary } from '@/api/articles';
import { Link, buildPath } from '@/app/router';
import { ClaimBadge } from '@/ui/Badge';
import { Button } from '@/ui/Button';

import { InlineRename } from '../shared/InlineRename';
import { RelativeTime } from '../shared/RelativeTime';

function words(count: number): string {
  return count === 1 ? '1 word' : `${count} words`;
}

function comments(count: number): string {
  return count === 1 ? '1 open comment' : `${count} open comments`;
}

/** What the writer may still want to deal with: open comments, marked claims no check has looked at yet, and the findings, each with its state's icon. Nothing at all is said when there is none: the article may simply not have been checked. */
function State({ article }: { article: ArticleSummary }) {
  const { findings } = article;
  const unchecked = article.claim_summary.unchecked;
  if (article.open_comment_count + unchecked + findings.contradicted + findings.unsupported + findings.needs_rechecking === 0) return null;
  return (
    <span className="article-row__state">
      {article.open_comment_count > 0 ? <span>{comments(article.open_comment_count)}</span> : null}
      {unchecked > 0 ? <span>{unchecked === 1 ? '1 claim to check' : `${unchecked} claims to check`}</span> : null}
      {findings.contradicted > 0 ? <ClaimBadge state="contradicted">{findings.contradicted} contradicted</ClaimBadge> : null}
      {findings.unsupported > 0 ? <ClaimBadge state="unsupported">{findings.unsupported} unsupported</ClaimBadge> : null}
      {findings.needs_rechecking > 0 ? <ClaimBadge state="recheck">{findings.needs_rechecking} to recheck</ClaimBadge> : null}
    </span>
  );
}

interface ArticleRowProps {
  article: ArticleSummary;
  /** The article is being copied. */
  duplicating: boolean;
  onRename: (article: ArticleSummary, title: string) => Promise<void>;
  onDuplicate: (article: ArticleSummary) => void;
  onDelete: (article: ArticleSummary) => void;
}

export function ArticleRow({ article, duplicating, onRename, onDuplicate, onDelete }: ArticleRowProps) {
  const [renaming, setRenaming] = useState(false);
  const renameButton = useRef<HTMLButtonElement>(null);
  const wasRenaming = useRef(false);
  const editor = buildPath('/projects/:projectId/articles/:articleId/editor', { projectId: article.project_id, articleId: article.id });

  // The field that had focus is gone: hand it back to the button that opened it.
  useEffect(() => {
    if (wasRenaming.current && !renaming) renameButton.current?.focus();
    wasRenaming.current = renaming;
  }, [renaming]);

  return (
    <li className="card article-row">
      <div className="article-row__about">
        {renaming ? (
          <InlineRename
            title={article.title}
            label={`Title of ${article.title}`}
            buttons
            onSave={(title) => onRename(article, title)}
            onClose={() => setRenaming(false)}
          />
        ) : (
          <>
            <Link to={editor} className="article-row__title">
              {article.title}
            </Link>
            <span className="article-row__meta">
              {words(article.word_count)} · changed <RelativeTime at={article.updated_at} />
            </span>
            <State article={article} />
          </>
        )}
      </div>
      <div className="article-row__actions">
        {renaming ? null : (
          <>
            <Button ref={renameButton} variant="quiet" aria-label={`Rename ${article.title}`} onClick={() => setRenaming(true)}>
              Rename
            </Button>
            <Button variant="quiet" aria-label={`Duplicate ${article.title}`} aria-disabled={duplicating} onClick={() => onDuplicate(article)}>
              {duplicating ? 'Duplicating…' : 'Duplicate'}
            </Button>
            <Button variant="quiet" aria-label={`Delete ${article.title}`} onClick={() => onDelete(article)}>
              Delete
            </Button>
          </>
        )}
        <Button href={editor} variant="outline" aria-label={`Open ${article.title}`}>
          Open
        </Button>
      </div>
    </li>
  );
}
