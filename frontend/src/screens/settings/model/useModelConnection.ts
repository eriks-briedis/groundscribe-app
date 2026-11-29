import { useCallback, useEffect, useState } from 'react';

import { getModelConnection } from '@/api/connections';

/** Whether the writer has a model connection, as far as is known. */
export type ConnectionState = 'unknown' | 'present' | 'none';

/**
 * Whether the writer has a model connection, asked once when the screen opens.
 *
 * An answer that cannot be read leaves it unknown: a check says for itself
 * when there is none, and no screen waits on this.
 */
export function useModelConnection(): { connection: ConnectionState; markMissing: () => void } {
  const [connection, setConnection] = useState<ConnectionState>('unknown');

  useEffect(() => {
    let current = true;
    getModelConnection().then(
      (saved) => current && setConnection(saved === null ? 'none' : 'present'),
      () => undefined,
    );
    return () => {
      current = false;
    };
  }, []);

  const markMissing = useCallback(() => setConnection('none'), []);
  return { connection, markMissing };
}
