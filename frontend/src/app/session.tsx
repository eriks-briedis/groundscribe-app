/**
 * Who is using the application.
 *
 * `/auth/status` is asked once, when the application starts; the answer also
 * carries the CSRF cookie every later command needs. After that the session
 * changes only through this module: a screen reports a sign-in, the header asks
 * to sign out, the API client reports a 401 from any request, and another tab
 * of the same browser says that it signed in or out.
 *
 * Nothing here navigates. The route guards read this state and decide where
 * the person belongs, so there is one place that maps "who" to "where".
 */
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';

import { getAuthStatus, signOut as sendSignOut, type User } from '@/api/auth';
import { ApiError, onUnauthorized } from '@/api/client';

import { openSessionLine, type SessionLine } from './sessionChannel';

/**
 * How the person came to be signed out, which decides what sign-in does next:
 * a session that ended under them returns them to where they were; one they
 * ended themselves does not.
 */
export type Departure = 'none' | 'lapsed' | 'signed-out';

export interface Session {
  status: 'loading' | 'error' | 'ready';
  /** Why the first answer could not be had, when `status` is `error`. */
  error: string | null;
  /** The installation has no accounts yet. */
  setupRequired: boolean;
  user: User | null;
  departure: Departure;
  /** Why signing out did not happen, until the next attempt. */
  signOutError: string | null;
  /** A screen signed someone in (sign-in, first-run setup, a setup link). */
  signedIn: (user: User) => void;
  signOut: () => Promise<void>;
  /** Ask `/auth/status` again after a failure. */
  retry: () => void;
}

const noop = () => undefined;

/** Outside a provider nobody is signed in, which is what a component test of a layout wants. */
const SIGNED_OUT: Session = {
  status: 'ready',
  error: null,
  setupRequired: false,
  user: null,
  departure: 'none',
  signOutError: null,
  signedIn: noop,
  signOut: async () => undefined,
  retry: noop,
};

const SessionContext = createContext<Session>(SIGNED_OUT);

type State = Pick<Session, 'status' | 'error' | 'setupRequired' | 'user' | 'departure' | 'signOutError'>;

const LOADING: State = { ...SIGNED_OUT, status: 'loading' };

function message(problem: unknown): string {
  return problem instanceof ApiError ? problem.detail : String(problem);
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>(LOADING);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    getAuthStatus()
      .then((status) => {
        if (!live) return;
        setState({
          ...SIGNED_OUT,
          setupRequired: status.setup_required,
          user: status.user,
        });
      })
      .catch((problem: unknown) => {
        if (!live) return;
        // Only a first answer that fails stops the application; a failed refresh leaves it as it was.
        setState((current) =>
          current.status === 'loading' ? { ...SIGNED_OUT, status: 'error', error: message(problem) } : current,
        );
      });
    return () => {
      live = false;
    };
  }, [attempt]);

  useEffect(() => {
    onUnauthorized(() =>
      setState((current) =>
        current.user ? { ...current, user: null, departure: 'lapsed' } : current,
      ),
    );
    return () => onUnauthorized(noop);
  }, []);

  const line = useRef<SessionLine | null>(null);

  useEffect(() => {
    const opened = openSessionLine((signal) => {
      if (signal === 'signed-out') {
        // The cookie is shared, so this tab is signed out too: drop what it shows at once.
        setState((current) => (current.user ? { ...SIGNED_OUT, departure: 'signed-out' } : current));
      } else {
        // Somebody signed in elsewhere, possibly somebody else: ask the server who it is now.
        setAttempt((value) => value + 1);
      }
    });
    line.current = opened;
    return () => {
      opened.close();
      line.current = null;
    };
  }, []);

  const signedIn = useCallback((user: User) => {
    setState({ ...SIGNED_OUT, user });
    line.current?.announce('signed-in');
  }, []);

  const signOut = useCallback(async () => {
    try {
      await sendSignOut();
    } catch (problem) {
      // A session the server no longer knows is already signed out.
      if (!(problem instanceof ApiError && problem.status === 401)) {
        setState((current) => ({ ...current, signOutError: message(problem) }));
        return;
      }
    }
    setState({ ...SIGNED_OUT, departure: 'signed-out' });
    line.current?.announce('signed-out');
  }, []);

  const retry = useCallback(() => {
    setState(LOADING);
    setAttempt((value) => value + 1);
  }, []);

  const value = useMemo<Session>(
    () => ({ ...state, signedIn, signOut, retry }),
    [state, signedIn, signOut, retry],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): Session {
  return useContext(SessionContext);
}

export function isAdministrator(user: User | null): boolean {
  return user?.role === 'administrator';
}
