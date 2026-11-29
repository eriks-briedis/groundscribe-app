/**
 * Light, dark, or whatever the operating system already decided.
 *
 * `system` is the default and leaves the root element unmarked, so the
 * stylesheet's `prefers-color-scheme` query answers and follows the OS without
 * a listener. Choosing a theme stamps `data-theme`, which the stylesheet lets
 * win in both directions.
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

import { Icon, type IconName } from '@/ui/Icon';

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

const OPTIONS: readonly { theme: Theme; icon: IconName; label: string }[] = [
  { theme: 'system', icon: 'screen', label: 'Follow the system theme' },
  { theme: 'light', icon: 'sun', label: 'Light theme' },
  { theme: 'dark', icon: 'moon', label: 'Dark theme' },
];

/** Three icons, the chosen one marked: following the system stays one click away. */
export function ThemeToggle() {
  const { theme, setTheme } = useTheme();

  return (
    <div className="theme-toggle" role="group" aria-label="Colour theme">
      {OPTIONS.map((option) => (
        <button
          key={option.theme}
          type="button"
          className="theme-toggle__option"
          aria-pressed={theme === option.theme}
          aria-label={option.label}
          title={option.label}
          onClick={() => setTheme(option.theme)}
        >
          <Icon name={option.icon} size={14} />
        </button>
      ))}
    </div>
  );
}
