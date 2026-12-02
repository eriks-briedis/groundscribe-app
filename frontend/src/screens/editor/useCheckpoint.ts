import { useCallback, useEffect, useRef } from 'react';

import { nameRevision, type ArticleRef } from '@/api/articles';

import type { ArticleClaimsState } from './claims/useArticleClaims';
import type { DocumentSaving } from './useDocumentSaving';

interface Checkpoint {
  /** Sends the text as it is now and leaves a kept version, waiting for the server for a few seconds at most. */
  checkpoint: () => Promise<void>;
  /**
   * Sends the text as it is now and gives the version it leaves a name, so that it can be found in Versions.
   * False, with nothing named, when the text could not be saved.
   */
  nameSaved: (article: ArticleRef, name: string) => Promise<boolean>;
  /** With sources and a model connection, every claim is looked at again: the text they are about has changed. */
  checkClaims: () => Promise<void>;
}

/** What follows a change that did not come from typing, such as a draft or an accepted edit. */
export function useCheckpoint(saving: DocumentSaving, claims: ArticleClaimsState): Checkpoint {
  const latest = useRef({ saving, claims });
  useEffect(() => {
    latest.current = { saving, claims };
  });

  const checkpoint = useCallback(async () => {
    const { saving: current } = latest.current;
    current.saveNow();
    await current.saveBeforeLeaving();
  }, []);

  const nameSaved = useCallback(
    async (article: ArticleRef, name: string) => {
      await checkpoint();
      // Not the render this began in: the save that was waited for has come in since.
      const { status, revision } = latest.current.saving.now();
      if (status !== 'saved') return false;
      await nameRevision(article, revision, name);
      return true;
    },
    [checkpoint],
  );

  const checkClaims = useCallback(async () => {
    const { claims: current } = latest.current;
    if (current.canCheck) await current.checkNow();
  }, []);

  return { checkpoint, nameSaved, checkClaims };
}
