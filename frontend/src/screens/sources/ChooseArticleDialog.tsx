import type { ArticleSummary } from '@/api/articles';
import { Button } from '@/ui/Button';
import { Dialog } from '@/ui/Dialog';

import { distinctNames } from '../shared/articleNames';

interface ChooseArticleDialogProps {
  /** The project's articles, as it lists them. */
  articles: readonly ArticleSummary[];
  /** What the choice is for, said as a sentence. */
  purpose: string;
  onPick: (article: ArticleSummary) => void;
  onPickNew: () => void;
  onClose: () => void;
}

/** Asks which article of a project some work is for, when the project has several: one of them, or a new one. */
export function ChooseArticleDialog({ articles, purpose, onPick, onPickNew, onClose }: ChooseArticleDialogProps) {
  const names = distinctNames(articles);
  return (
    <Dialog open onClose={onClose} title="Which article?" description={purpose} width={480}>
      <ul className="article-choices" aria-label="Articles">
        {articles.map((article) => (
          <li key={article.id}>
            <Button variant="secondary" onClick={() => onPick(article)}>
              {names.get(article.id)}
            </Button>
          </li>
        ))}
        <li>
          <Button variant="outline" onClick={onPickNew}>
            New article
          </Button>
        </li>
      </ul>
    </Dialog>
  );
}
