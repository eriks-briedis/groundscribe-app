/**
 * Two kinds of tab strip that look alike and behave differently.
 *
 * `Tabs` switches panels inside one view: a tablist with roving focus, where
 * the arrow keys move between tabs.
 *
 * `NavTabs` moves between pages: a list of links, one marked `aria-current`.
 * The header's navigation, the settings menu and the editor's side-panel
 * switch are all this kind.
 */
import { useId, useRef, type KeyboardEvent, type ReactNode } from 'react';

import { Link, isCurrentPath, useRoute } from '@/app/router';

import './Tabs.css';

/**
 * - `underline`: equal-width tabs with a line under the active one.
 * - `pill`: compact tabs, the active one tinted.
 * - `menu`: a vertical list, the active item filled.
 */
export type TabsVariant = 'underline' | 'pill' | 'menu';

export interface TabItem<Id extends string = string> {
  id: Id;
  label: ReactNode;
  panel: ReactNode;
}

export interface TabsProps<Id extends string = string> {
  /** Names the tablist for assistive technology. */
  label: string;
  tabs: readonly TabItem<Id>[];
  value: Id;
  onChange: (id: Id) => void;
  variant?: 'underline' | 'pill';
}

export function Tabs<Id extends string = string>({
  label,
  tabs,
  value,
  onChange,
  variant = 'underline',
}: TabsProps<Id>) {
  const base = useId();
  const list = useRef<HTMLDivElement>(null);
  const active = tabs.find((tab) => tab.id === value) ?? tabs[0];

  const select = (index: number) => {
    const tab = tabs[(index + tabs.length) % tabs.length];
    if (!tab) return;
    onChange(tab.id);
    list.current?.querySelector<HTMLElement>(`[data-tab="${CSS.escape(tab.id)}"]`)?.focus();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const current = tabs.findIndex((tab) => tab.id === active?.id);
    const moves: Record<string, number> = {
      ArrowRight: current + 1,
      ArrowLeft: current - 1,
      Home: 0,
      End: tabs.length - 1,
    };
    const next = moves[event.key];
    if (next === undefined) return;
    event.preventDefault();
    select(next);
  };

  return (
    <div className="tabs">
      <div
        ref={list}
        className={`tab-strip tab-strip--${variant}`}
        role="tablist"
        aria-label={label}
        onKeyDown={handleKeyDown}
      >
        {tabs.map((tab) => {
          const selected = tab.id === active?.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              id={`${base}-tab-${tab.id}`}
              data-tab={tab.id}
              className="tab-strip__item"
              aria-selected={selected}
              aria-controls={`${base}-panel-${tab.id}`}
              tabIndex={selected ? 0 : -1}
              onClick={() => onChange(tab.id)}
            >
              {tab.label}
            </button>
          );
        })}
      </div>
      {active ? (
        <div
          role="tabpanel"
          id={`${base}-panel-${active.id}`}
          aria-labelledby={`${base}-tab-${active.id}`}
          tabIndex={0}
          className="tabs__panel"
        >
          {active.panel}
        </div>
      ) : null}
    </div>
  );
}

export interface NavTabItem {
  to: string;
  label: ReactNode;
  /** The path prefix that marks this item current, when it is wider than `to`. */
  match?: string;
  /** Current only on the path itself, not on the pages under it. */
  exact?: boolean;
}

export interface NavTabsProps {
  /** Names the navigation landmark: "Main", "Project", "Settings". */
  label: string;
  items: readonly NavTabItem[];
  variant?: TabsVariant;
  /** Moves to a tab's page in place of the router, for a screen that must finish something first. */
  goTo?: (to: string) => void;
}

export function NavTabs({ label, items, variant = 'pill', goTo }: NavTabsProps) {
  const { pathname } = useRoute();
  return (
    <nav className={`tab-strip tab-strip--${variant}`} aria-label={label}>
      {items.map((item) => {
        const current = isCurrentPath(pathname, item.match ?? item.to, item.exact);
        return (
          <Link
            key={item.to}
            to={item.to}
            goTo={goTo}
            className="tab-strip__item"
            aria-current={current ? 'page' : undefined}
          >
            {item.label}
          </Link>
        );
      })}
    </nav>
  );
}
