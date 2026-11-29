import { useCallback, useEffect, useRef, useState } from 'react';

import { ApiError } from '@/api/client';
import {
  deleteSource,
  listSources,
  pasteSource,
  replaceSource,
  retrySource,
  updateSource,
  type Source,
  type SourceRole,
} from '@/api/sources';

import { useJobFollowing } from './useJobFollowing';
import { useUploadQueue, type Batch, type Upload } from './useUploadQueue';

export interface ProjectSources {
  /** The project's sources as the server has them, oldest first. */
  sources: Source[];
  /** Files on their way, shown after the sources. */
  uploads: Upload[];
  batch: Batch | null;
  loading: boolean;
  /** Why the list could not be loaded, until it is. */
  error: string | null;
  reload: () => void;
  add: (files: readonly File[], role?: SourceRole) => void;
  tryAgain: (uploadId: string) => void;
  dismiss: (uploadId: string) => void;
  /** Each of these throws the server's refusal, for the control that asked to say. */
  paste: (name: string, text: string) => Promise<void>;
  remove: (sourceId: string) => Promise<void>;
  rename: (sourceId: string, name: string) => Promise<void>;
  setRole: (sourceId: string, role: SourceRole) => Promise<void>;
  replace: (sourceId: string, file: File) => Promise<void>;
  retry: (sourceId: string) => Promise<void>;
}

/** The sources of one project, kept up to date: the one list the Sources screen and the editor's rail share. */
export function useProjectSources(projectId: string): ProjectSources {
  const [sources, setSources] = useState<Source[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  // Counts what this tab changed; a list that was asked for before a change is out of date when it arrives.
  const changes = useRef(0);

  const upsert = useCallback((source: Source) => {
    changes.current += 1;
    setSources((all) =>
      all.some((entry) => entry.id === source.id)
        ? all.map((entry) => (entry.id === source.id ? source : entry))
        : [...all, source],
    );
  }, []);

  /** Reads the list. A background read that fails says nothing: the list on screen is still right, and the next read tries again. */
  const refresh = useCallback(
    async (quiet: boolean) => {
      const asked = changes.current;
      try {
        const listed = await listSources(projectId);
        if (changes.current === asked) setSources(listed);
        setError(null);
      } catch (failure) {
        if (!quiet) setError(failure instanceof ApiError ? failure.detail : String(failure));
      } finally {
        setLoading(false);
      }
    },
    [projectId],
  );
  const refreshQuietly = useCallback(() => void refresh(true), [refresh]);
  const reload = useCallback(() => void refresh(false), [refresh]);

  useEffect(() => {
    setLoading(true);
    void refresh(false);
  }, [refresh]);

  useJobFollowing(projectId, sources, upsert, refreshQuietly);
  const queue = useUploadQueue(projectId, upsert);

  const paste = async (name: string, text: string) => upsert(await pasteSource(projectId, { name, text }));
  const rename = async (sourceId: string, name: string) => upsert(await updateSource(projectId, sourceId, { name }));
  const setRole = async (sourceId: string, role: SourceRole) => upsert(await updateSource(projectId, sourceId, { role }));
  const replace = async (sourceId: string, file: File) => upsert(await replaceSource(projectId, sourceId, file));
  const retry = async (sourceId: string) => upsert(await retrySource(projectId, sourceId));
  const remove = async (sourceId: string) => {
    await deleteSource(projectId, sourceId);
    changes.current += 1;
    setSources((all) => all.filter((entry) => entry.id !== sourceId));
  };

  return {
    sources,
    uploads: queue.uploads,
    batch: queue.batch,
    loading,
    error,
    reload,
    add: queue.add,
    tryAgain: queue.tryAgain,
    dismiss: queue.dismiss,
    paste,
    remove,
    rename,
    setRole,
    replace,
    retry,
  };
}
