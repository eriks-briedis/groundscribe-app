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
  useRef,
  useSyncExternalStore,
  type AnchorHTMLAttributes,
  type MouseEvent,
  type ReactNode,
  type Ref,
} from 'react';

export type RouteParams = Readonly<Record<string, string>>;

/** A screen at a path. `:name` segments become `params.name`. */
export interface ScreenRoute {
  path: string;
  /** A stable name for the screen, for navigation highlights and tests. */
  name: string;
  /** What the screen is called in the browser tab and its history. */
  title: string;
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
  /** The matched screen's title, or `null` when nothing matched. */
  title: string | null;
  /** The matched pattern, e.g. `/projects/:projectId/articles/:articleId/editor`. */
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

/** Fill a pattern's parameters: `buildPath('/projects/:projectId/sources', { projectId })`. */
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

/**
 * For a move that has to wait for something first, such as a request: the function it returns goes to
 * `to` only if the person is still on the page they were on when it was made, so that an answer that comes
 * late does not pull them back from where they went since.
 */
export function navigateFromHere(): (to: string, options?: NavigateOptions) => void {
  const { pathname } = window.location;
  return (to, options) => {
    if (window.location.pathname === pathname) navigate(to, options);
  };
}

/* Rendering ------------------------------------------------------------ */

const EMPTY: RouteParams = Object.freeze({});

const RouteContext = createContext<CurrentRoute>({
  pathname: '/',
  search: '',
  name: null,
  title: null,
  pattern: null,
  params: EMPTY,
});

const PRODUCT = 'GroundScribe';

const tabTitle = (title: string) => `${title} · ${PRODUCT}`;

/**
 * Names the screen in the browser tab, its history and to a screen reader.
 *
 * Rendered by whatever decides what is shown (the guard, the not-found
 * screen) rather than set from the route alone: an address a person may not
 * open must not be named by its title either.
 */
export function PageTitle({ title }: { title: string | null }) {
  useEffect(() => {
    if (title !== null) document.title = tabTitle(title);
  }, [title]);
  return null;
}

/**
 * Names the screen after something only it knows, such as the article's title.
 *
 * Takes the place of the route's own title while it is mounted with one;
 * with `null`, or once unmounted, the route's title is back.
 */
export function usePageTitle(title: string | null): void {
  const { title: routeTitle } = useRoute();
  useEffect(() => {
    if (title === null) return undefined;
    document.title = tabTitle(title);
    return () => {
      if (routeTitle !== null) document.title = tabTitle(routeTitle);
    };
  }, [title, routeTitle]);
}

/** The main region of the screen now shown. */
function mainRegion(): HTMLElement | null {
  return document.querySelector('main');
}

function focusWithoutTabStop(element: HTMLElement): void {
  if (!element.hasAttribute('tabindex')) element.tabIndex = -1;
  element.focus();
}

/**
 * The first thing Tab reaches: a way past the header and navigation that
 * every screen repeats. It moves focus itself instead of following `#main`,
 * so the address stays what the router put there.
 */
function SkipLink() {
  const skip = (event: MouseEvent<HTMLAnchorElement>) => {
    event.preventDefault();
    const main = mainRegion();
    if (main) focusWithoutTabStop(main);
  };
  return (
    <a className="skip-link" href="#main" onClick={skip}>
      Skip to content
    </a>
  );
}

/** Puts focus in the screen now shown; false while it has no main region to put it in. */
function focusScreen(): boolean {
  const main = mainRegion();
  if (!main) return false;
  if (main.contains(document.activeElement)) return true;
  // A heading inside editable text belongs to the article being written, not to the screen.
  const heading = [...main.querySelectorAll('h1')].find((candidate) => !candidate.closest('[contenteditable]'));
  focusWithoutTabStop(heading ?? main);
  return true;
}

/**
 * After a change of screen, puts focus on the new screen's heading, or its
 * main region when it has none. Without this a page that does not reload
 * leaves focus on a link that is gone and announces nothing. A field the
 * new screen focused itself keeps the focus.
 */
function useFocusOnNavigation(pathname: string): void {
  const shown = useRef(pathname);
  useEffect(() => {
    if (shown.current === pathname) return undefined;
    shown.current = pathname;
    if (focusScreen()) return undefined;
    // A screen that is still loading has no main region yet: wait for it to appear.
    const observer = new MutationObserver(() => {
      if (focusScreen()) observer.disconnect();
    });
    observer.observe(document.body, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, [pathname]);
}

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
      title: screen?.title ?? null,
      pattern: match?.route.path ?? null,
      params: match?.params ?? EMPTY,
    };
  }, [match, pathname, search]);

  useFocusOnNavigation(pathname);

  let content: ReactNode = notFound;
  if (match) {
    content =
      'redirectTo' in match.route ? (
        <Redirect to={buildPath(match.route.redirectTo, { ...match.params })} />
      ) : (
        match.route.render(match.params)
      );
  }

  return (
    <RouteContext.Provider value={value}>
      <SkipLink />
      {content}
    </RouteContext.Provider>
  );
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
  /** Moves to `to` in place of the router, for a screen that must finish something first. */
  goTo?: (to: string) => void;
  ref?: Ref<HTMLAnchorElement>;
}

/**
 * A real anchor that navigates without a page load.
 *
 * It stays an `<a href>` so it can be opened in a new tab, copied and focused
 * like any link; only an unmodified primary click is intercepted.
 */
export function Link({ to, replace, goTo, onClick, target, children, ...rest }: LinkProps) {
  const handleClick = (event: MouseEvent<HTMLAnchorElement>) => {
    onClick?.(event);
    if (event.defaultPrevented) return;
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (target && target !== '_self') return;
    if (!isInternal(to)) return;
    event.preventDefault();
    if (goTo) goTo(to);
    else navigate(to, { replace });
  };

  return (
    <a href={to} target={target} onClick={handleClick} {...rest}>
      {children}
    </a>
  );
}
