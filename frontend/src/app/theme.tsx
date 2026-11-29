/**
 * Light, dark, or whatever the operating system already decided.
 *
 * `system` is the default and leaves the root element unmarked, so the
 * stylesheet's `prefers-color-scheme` query answers and follows the OS without
 * a listener. Choosing a theme stamps `data-theme`, which the stylesheet lets
 * win in both directions. The toggle chooses between light and dark; a visitor
 * who never touches it keeps following the system.
 */
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';

import { Icon } from '@/ui/Icon';

export type Theme = 'system' | 'light' | 'dark';

/** Where the choice is kept between visits. */
export const THEME_KEY = 'groundscribe:theme';

const THEMES: readonly Theme[] = ['system', 'light', 'dark'];

interface ThemeState {
  theme: Theme;
  setTheme: (theme: Theme) => void;
}

const ThemeContext = createContext<ThemeState>({ theme: 'system', setTheme: () => undefined });

function isTheme(value: unknown): value is Theme {
  return typeof value === 'string' && (THEMES as readonly string[]).includes(value);
}

/** The stored choice, or `system` when there is none — or no storage to ask. */
function storedTheme(): Theme {
  try {
    const stored = globalThis.localStorage?.getItem(THEME_KEY);
    return isTheme(stored) ? stored : 'system';
  } catch {
    // Storage can be blocked; that must not stop the application rendering.
    return 'system';
  }
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<Theme>(storedTheme);

  useEffect(() => {
    const root = globalThis.document?.documentElement;
    if (!root) return;
    if (theme === 'system') root.removeAttribute('data-theme');
    else root.setAttribute('data-theme', theme);
  }, [theme]);

  const setTheme = useCallback((next: Theme) => {
    setThemeState(next);
    try {
      globalThis.localStorage?.setItem(THEME_KEY, next);
    } catch {
      // A preference that could not be saved is still a preference for this tab.
    }
  }, []);

  const value = useMemo(() => ({ theme, setTheme }), [theme, setTheme]);
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

function useTheme(): ThemeState {
  return useContext(ThemeContext);
}

const SYSTEM_DARK = '(prefers-color-scheme: dark)';

/** Whether the operating system asks for dark, kept current while it is the one deciding. */
function useSystemDark(): boolean {
  const [dark, setDark] = useState(() => globalThis.matchMedia?.(SYSTEM_DARK).matches ?? false);

  useEffect(() => {
    const query = globalThis.matchMedia?.(SYSTEM_DARK);
    if (!query) return;
    const update = () => setDark(query.matches);
    query.addEventListener('change', update);
    return () => query.removeEventListener('change', update);
  }, []);

  return dark;
}

/**
 * One switch, sun on one side and moon on the other. It shows what the page
 * looks like now, the system's choice included, and a click picks the other.
 */
export function ThemeToggle() {
  const { theme, setTheme } = useTheme();
  const systemDark = useSystemDark();
  const dark = theme === 'system' ? systemDark : theme === 'dark';

  return (
    <button
      type="button"
      role="switch"
      className="theme-toggle"
      aria-checked={dark}
      aria-label="Dark theme"
      title={dark ? 'Switch to the light theme' : 'Switch to the dark theme'}
      onClick={() => setTheme(dark ? 'light' : 'dark')}
    >
      <span className="theme-toggle__side" data-active={!dark}>
        <Icon name="sun" size={14} />
      </span>
      <span className="theme-toggle__side" data-active={dark}>
        <Icon name="moon" size={14} />
      </span>
    </button>
  );
}
