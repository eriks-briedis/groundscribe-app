import type { ReactNode } from 'react';

import { Icon, type IconName } from './Icon';

import './EmptyState.css';

export interface EmptyStateProps {
  title: ReactNode;
  description?: ReactNode;
  icon?: IconName;
  /** What to do about it: usually one button. */
  action?: ReactNode;
  /** The title is the page's heading when nothing else on the page is. */
  headingLevel?: 1 | 2;
}

/** What a view shows when it has nothing to list yet. */
export function EmptyState({ title, description, icon, action, headingLevel = 2 }: EmptyStateProps) {
  const Heading = `h${headingLevel}` as const;
  return (
    <div className="empty-state">
      {icon ? <Icon name={icon} size={28} strokeWidth={1.6} className="empty-state__icon" /> : null}
      <Heading className="empty-state__title">{title}</Heading>
      {description ? <p className="empty-state__description">{description}</p> : null}
      {action ? <div className="empty-state__action">{action}</div> : null}
    </div>
  );
}
