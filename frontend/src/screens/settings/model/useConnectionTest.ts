import { useEffect, useRef, useState } from 'react';

import { testModelConnection, type ConnectionSettings } from '@/api/connections';
import { ApiError } from '@/api/client';

import { useCountdown } from '../../auth/useCountdown';
import { sameSettings, type TestedSettings } from './settings';

/** A refusal of a test, and the settings it was a refusal of. */
export interface TestProblem {
  detail: string;
  field: string | null;
  settings: ConnectionSettings;
}

/** Runs the connection test and keeps its latest answer. Nothing is sent until `run` is called. */
export function useConnectionTest() {
  const [tested, setTested] = useState<TestedSettings | null>(null);
  const [modelIds, setModelIds] = useState<string[]>([]);
  const [testing, setTesting] = useState(false);
  const [problem, setProblem] = useState<TestProblem | null>(null);
  const [retryUntil, setRetryUntil] = useState<number | null>(null);
  const waitSeconds = useCountdown(retryUntil);

  // A test outlives the screen; its answer must not be written into one that is gone.
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const run = async (settings: ConnectionSettings) => {
    setTesting(true);
    setProblem(null);
    try {
      const answer = await testModelConnection(settings);
      if (!mounted.current) return;
      setTested({ settings, testId: answer.test_id, report: answer.report });
      setModelIds(answer.model_ids);
    } catch (failure) {
      if (!mounted.current) return;
      const refusal = failure instanceof ApiError ? failure : null;
      setProblem({ detail: refusal?.detail ?? String(failure), field: refusal?.field ?? null, settings });
      if (refusal?.status === 429 && refusal.retryAfter !== null) {
        setRetryUntil(Date.now() + refusal.retryAfter * 1000);
      }
    } finally {
      if (mounted.current) setTesting(false);
    }
  };

  return {
    tested,
    modelIds,
    testing,
    waitSeconds,
    run,
    /** Drops the test of this visit, for when the stored connection has taken its place. */
    forget: () => setTested(null),
    /** The refusal to show, while the form still holds the settings it was about. */
    problemFor: (current: ConnectionSettings) =>
      problem && sameSettings(problem.settings, current) ? problem : null,
    /** The test to attach to a save: only one run for exactly these settings. */
    testIdFor: (current: ConnectionSettings) =>
      tested && sameSettings(tested.settings, current) ? tested.testId : null,
  };
}
