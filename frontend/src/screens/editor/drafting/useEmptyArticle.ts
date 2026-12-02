import { useRef, useState } from 'react';

import type { StoredDocument } from '@/api/articles';

import { isEmptyArticle } from '../../sources/emptyArticle';

/** Whether the article has no text at all, kept up to date from the editor's changes. */
export function useEmptyArticle(initial: StoredDocument): { empty: boolean; observe: (document: StoredDocument) => void } {
  const [empty, setEmpty] = useState(() => isEmptyArticle(initial));
  // Most changes leave the answer as it was, and then nothing needs to render.
  const known = useRef(empty);
  const observe = (document: StoredDocument) => {
    const now = isEmptyArticle(document);
    if (now === known.current) return;
    known.current = now;
    setEmpty(now);
  };
  return { empty, observe };
}
