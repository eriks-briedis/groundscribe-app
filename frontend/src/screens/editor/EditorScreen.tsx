import type { ArticleRef } from '@/api/articles';
import { NotFoundScreen } from '@/app/NotFound';
import { useResource } from '@/app/resource';
import { useSession } from '@/app/session';

import { PendingPage } from '../shared/PendingPage';
import { useArticleRef } from '../shared/useArticleRef';

import { OpenedEditor } from './OpenedEditor';
import { openForEditing } from './openForEditing';

import './editor-screen.css';

function OpenArticle({ userId, article }: { userId: string; article: ArticleRef }) {
  const opened = useResource(() => openForEditing(userId, article), [userId, article]);

  if (opened.errorStatus === 404) return <NotFoundScreen />;
  if (opened.data !== null) {
    return <OpenedEditor userId={userId} opened={opened.data.opened} recovery={opened.data.recovery} />;
  }

  return (
    <PendingPage
      opening="Opening the article"
      failure="This article could not be opened."
      error={opened.error}
      onRetry={opened.reload}
    />
  );
}

export function EditorScreen({ projectId, articleId }: { projectId: string; articleId: string }) {
  const { user } = useSession();
  const article = useArticleRef(projectId, articleId);
  // The route admits only people who are signed in; the safety copies are theirs, so nothing opens without one.
  return user === null ? null : <OpenArticle userId={user.id} article={article} />;
}
