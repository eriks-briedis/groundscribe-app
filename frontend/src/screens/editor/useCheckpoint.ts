import { useCallback, useEffect, useRef } from 'react';

import type { ProjectClaimsState } from './claims/useProjectClaims';
import type { DocumentSaving } from './useDocumentSaving';

interface Checkpoint {
  /** Sends the text as it is now and leaves a kept version, waiting for the server for a few seconds at most. */
  checkpoint: () => Promise<void>;
  /** With sources and a model connection, every claim is looked at again: the text they are about has changed. */
  checkClaims: () => Promise<void>;
}

/** What follows a change that did not come from typing, such as a draft or an accepted edit. */
export function useCheckpoint(saving: DocumentSaving, claims: ProjectClaimsState): Checkpoint {
  const latest = useRef({ saving, claims });
  useEffect(() => {
    latest.current = { saving, claims };
  });

  const checkpoint = useCallback(async () => {
    const { saving: current } = latest.current;
    current.saveNow();
    await current.saveBeforeLeaving();
  }, []);

  const checkClaims = useCallback(async () => {
    const { claims: current } = latest.current;
    if (current.canCheck) await current.checkNow();
  }, []);

  return { checkpoint, checkClaims };
}
