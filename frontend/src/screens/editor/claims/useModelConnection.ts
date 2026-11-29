import { useCallback, useEffect, useState } from 'react';

import { getModelConnection } from '@/api/connections';

import type { ConnectionState } from './shouldAutoCheck';

/**
 * Whether the writer has a model connection, asked once when the editor opens.
 *
 * An answer that cannot be read leaves it unknown: a check says for itself
 * when there is none, and the editor never waits on this.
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
