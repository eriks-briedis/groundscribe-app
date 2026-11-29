import { useCallback, useRef, useState } from 'react';

import { ApiError } from '@/api/client';
import { uploadSource, type Source, type SourceRole } from '@/api/sources';

/** A file on its way to the server: shown at once, so the list never waits for the answer. */
export interface Upload {
  id: string;
  name: string;
  size: number;
  file: File;
  role: SourceRole;
  /** Why the server did not take it, until the person tries again or removes it. */
  error: string | null;
}

/** How a run of files added together is going; the files that failed are the uploads that still have an error. */
export interface Batch {
  total: number;
  added: number;
}

interface UploadQueue {
  uploads: Upload[];
  batch: Batch | null;
  add: (files: readonly File[], role?: SourceRole) => void;
  tryAgain: (id: string) => void;
  dismiss: (id: string) => void;
}

const failureSentence = (failure: unknown) => (failure instanceof ApiError ? failure.detail : String(failure));

/**
 * Sends files one at a time, in the order they were given.
 *
 * One at a time so that a slow connection is not saturated and each failure
 * belongs to one file. A failure ends only its own file. The queue is not
 * cancelled when the screen goes: a person who moves on from a drop expects
 * the rest of it to arrive.
 */
export function useUploadQueue(projectId: string, onAdded: (source: Source) => void): UploadQueue {
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [batch, setBatch] = useState<Batch | null>(null);
  const current = useRef(uploads);
  current.current = uploads;
  const turn = useRef<Promise<void>>(Promise.resolve());
  const counter = useRef(0);

  const send = useCallback(
    (upload: Upload) => {
      turn.current = turn.current.then(async () => {
        try {
          const added = await uploadSource(projectId, upload.file, upload.role);
          setUploads((all) => all.filter((entry) => entry.id !== upload.id));
          setBatch((now) => (now ? { ...now, added: now.added + 1 } : now));
          onAdded(added);
        } catch (failure) {
          const error = failureSentence(failure);
          setUploads((all) => all.map((entry) => (entry.id === upload.id ? { ...entry, error } : entry)));
        }
      });
    },
    [projectId, onAdded],
  );

  const add = useCallback(
    (files: readonly File[], role: SourceRole = 'source') => {
      if (files.length === 0) return;
      const entries = files.map((file): Upload => {
        counter.current += 1;
        return { id: `upload-${counter.current}`, name: file.name, size: file.size, file, role, error: null };
      });
      setUploads((all) => [...all, ...entries]);
      setBatch((now) => {
        const finished = now === null || now.added + current.current.filter((entry) => entry.error !== null).length >= now.total;
        return finished ? { total: entries.length, added: 0 } : { ...now, total: now.total + entries.length };
      });
      for (const entry of entries) send(entry);
    },
    [send],
  );

  const tryAgain = useCallback(
    (id: string) => {
      const upload = current.current.find((entry) => entry.id === id);
      if (!upload) return;
      setUploads((all) => all.map((entry) => (entry.id === id ? { ...entry, error: null } : entry)));
      send({ ...upload, error: null });
    },
    [send],
  );

  const dismiss = useCallback((id: string) => {
    const upload = current.current.find((entry) => entry.id === id);
    setUploads((all) => all.filter((entry) => entry.id !== id));
    if (upload?.error) setBatch((now) => (now ? { ...now, total: now.total - 1 } : now));
  }, []);

  return { uploads, batch, add, tryAgain, dismiss };
}
