import type { ReactNode, Ref } from 'react';

import type { LeavingSaving } from '../LeavingLink';

import { EmptyArticleHint } from './EmptyArticleHint';

import './drafting.css';

interface ArticleFrameProps {
  projectId: string;
  saving: LeavingSaving;
  /** The article has no text yet. */
  empty: boolean;
  children: ReactNode;
  /** The frame's element, for measuring the room the article has. */
  ref?: Ref<HTMLDivElement>;
}

/** The editor, with the hint to draft laid over the empty page beneath its first line. */
export function ArticleFrame({ projectId, saving, empty, children, ref }: ArticleFrameProps) {
  return (
    <div ref={ref} className={empty ? 'article-frame article-frame--empty' : 'article-frame'}>
      {children}
      {empty ? <EmptyArticleHint projectId={projectId} saving={saving} /> : null}
    </div>
  );
}
