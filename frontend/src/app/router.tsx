/**
 * A path router on the History API.
 *
 * The application has a dozen routes and needs four things from a router: match
 * a path against a table, read its parameters, change the address without a
 * page load, and say so to whoever is rendering. That is this file; a library
 * would bring loaders, nested layouts and data APIs that nothing here uses.
 *
 * The browser's address is the single source of truth. `navigate` writes to it
 * and announces the change; `Router` subscribes and re-renders. Nothing keeps a
 * second copy of "where we are".
 */
import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useSyncExternalStore,
  type AnchorHTMLAttributes,
  type MouseEvent,
  type ReactNode,
} from 'react';

export type RouteParams = Readonly<Record<string, string>>;

/** A screen at a path. `:name` segments become `params.name`. */
export interface ScreenRoute {
  path: string;
  /** A stable name for the screen, for navigation highlights and tests. */
  name: string;
  render: (params: RouteParams) => ReactNode;
}

/** A path that only forwards to another one. */
export interface RedirectRoute {
  path: string;
  redirectTo: string;
}

export type Route = ScreenRoute | RedirectRoute;

export interface RouteMatch {
  route: Route;
  params: RouteParams;
}

/** What `useRoute` reports about the current address. */
export interface CurrentRoute {
  pathname: string;
  search: string;
  /** The matched route's name, or `null` when nothing matched. */
  name: string | null;
  /** The matched pattern, e.g. `/projects/:projectId/editor`. */
  pattern: string | null;
  params: RouteParams;
}

function segments(path: string): string[] {
  return path.split('/').filter((segment) => segment !== '');
}

function decode(value: string): string | null {
  try {
    return decodeURIComponent(value);
  } catch {
    return null;
  }
}

/**
 * Match one pattern against a pathname.
 *
 * Whole segments only, and a trailing slash is not significant. A malformed
 * percent-escape is a non-match rather than an exception.
 */
export function matchPath(pattern: string, pathname: string): RouteParams | null {
  const wanted = segments(pattern);
  const given = segments(pathname);
  if (wanted.length !== given.length) return null;

  const params: Record<string, string> = {};
  for (const [index, want] of wanted.entries()) {
    const got = given[index];
    if (got === undefined) return null;
    if (want.startsWith(':')) {
      const value = decode(got);
      if (value === null) return null;
      params[want.slice(1)] = value;
    } else if (want !== got) {
      return null;
    }
  }
  return params;
}

/** The first route in the table that matches, in table order. */
export function matchRoute(routes: readonly Route[], pathname: string): RouteMatch | null {
  for (const route of routes) {
    const params = matchPath(route.path, pathname);
    if (params) return { route, params };
  }
  return null;
}

/** Fill a pattern's parameters: `buildPath('/projects/:projectId/editor', { projectId })`. */
export function buildPath(pattern: string, params: Record<string, string> = {}): string {
  const built = segments(pattern).map((segment) => {
    if (!segment.startsWith(':')) return segment;
    const value = params[segment.slice(1)];
    if (value === undefined) throw new Error(`buildPath: no value for ${segment} in ${pattern}`);
    return encodeURIComponent(value);
  });
  return `/${built.join('/')}`;
}

/**
 * Whether `to` is the current place, for `aria-current`.
 *
 * A prefix match by default, so "Settings" stays lit on `/settings/password`;
 * `exact` asks for the path itself.
 */
export function isCurrentPath(pathname: string, to: string, exact = false): boolean {
  const here = segments(pathname);
  const there = segments(to.split(/[?#]/)[0] ?? '');
  if (exact ? here.length !== there.length : here.length < there.length) return false;
  return there.every((segment, index) => here[index] === segment);
}

/* The address, as an external store ----------------------------------- */

const CHANGE_EVENT = 'groundscribe:navigate';

function subscribe(onChange: () => void): () => void {
  window.addEventListener('popstate', onChange);
  window.addEventListener(CHANGE_EVENT, onChange);
  return () => {
    window.removeEventListener('popstate', onChange);
    window.removeEventListener(CHANGE_EVENT, onChange);
  };
}

function address(): string {
  return `${window.location.pathname}${window.location.search}`;
}

export interface NavigateOptions {
  /** Replace the current history entry instead of adding one. */
  replace?: boolean;
}

/** Go to a path inside the application. Usable outside components. */
export function navigate(to: string, options: NavigateOptions = {}): void {
  if (to === `${address()}${window.location.hash}`) return;
  if (options.replace) window.history.replaceState(null, '', to);
  else window.history.pushState(null, '', to);
  window.dispatchEvent(new Event(CHANGE_EVENT));
}

/* Rendering ------------------------------------------------------------ */

const EMPTY: RouteParams = Object.freeze({});

const RouteContext = createContext<CurrentRoute>({
  pathname: '/',
  search: '',
  name: null,
  pattern: null,
  params: EMPTY,
});

/** Replace the current address with another one, as soon as this renders. */
export function Redirect({ to }: { to: string }) {
  useEffect(() => {
    navigate(to, { replace: true });
  }, [to]);
  return null;
}

export interface RouterProps {
  routes: readonly Route[];
  /** Rendered when no route matches. */
  notFound: ReactNode;
}

/** Render the screen for the current address, and keep doing so as it changes. */
export function Router({ routes, notFound }: RouterProps) {
  const current = useSyncExternalStore(subscribe, address);
  const queryAt = current.indexOf('?');
  const pathname = queryAt < 0 ? current : current.slice(0, queryAt);
  const search = queryAt < 0 ? '' : current.slice(queryAt);

  const match = useMemo(() => matchRoute(routes, pathname), [routes, pathname]);

  const value = useMemo<CurrentRoute>(() => {
    const screen = match && 'render' in match.route ? match.route : null;
    return {
      pathname,
      search,
      name: screen?.name ?? null,
      pattern: match?.route.path ?? null,
      params: match?.params ?? EMPTY,
    };
  }, [match, pathname, search]);

  let content: ReactNode = notFound;
  if (match) {
    content =
      'redirectTo' in match.route ? (
        <Redirect to={buildPath(match.route.redirectTo, { ...match.params })} />
      ) : (
        match.route.render(match.params)
      );
  }

  return <RouteContext.Provider value={value}>{content}</RouteContext.Provider>;
}

/** The current address and what it matched. */
export function useRoute(): CurrentRoute {
  return useContext(RouteContext);
}

/** Internal paths start with one slash; everything else is the browser's business. */
function isInternal(href: string): boolean {
  return href.startsWith('/') && !href.startsWith('//');
}

export interface LinkProps extends Omit<AnchorHTMLAttributes<HTMLAnchorElement>, 'href'> {
  to: string;
  replace?: boolean;
}

/**
 * A real anchor that navigates without a page load.
 *
 * It stays an `<a href>` so it can be opened in a new tab, copied and focused
 * like any link; only an unmodified primary click is intercepted.
 */
export function Link({ to, replace, onClick, target, children, ...rest }: LinkProps) {
  const handleClick = (event: MouseEvent<HTMLAnchorElement>) => {
    onClick?.(event);
    if (event.defaultPrevented) return;
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (target && target !== '_self') return;
    if (!isInternal(to)) return;
    event.preventDefault();
    navigate(to, { replace });
  };

  return (
    <a href={to} target={target} onClick={handleClick} {...rest}>
      {children}
    </a>
  );
}
