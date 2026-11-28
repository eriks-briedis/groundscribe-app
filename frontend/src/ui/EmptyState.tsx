import type { ReactNode } from 'react';

import { Icon, type IconName } from './Icon';

import './EmptyState.css';

export interface EmptyStateProps {
  title: ReactNode;
  description?: ReactNode;
  icon?: IconName;
  /** What to do about it: usually one button. */
  action?: ReactNode;
}

/** What a view shows when it has nothing to list yet. */
export function EmptyState({ title, description, icon, action }: EmptyStateProps) {
  return (
    <div className="empty-state">
      {icon ? <Icon name={icon} size={28} strokeWidth={1.6} className="empty-state__icon" /> : null}
      <h2 className="empty-state__title">{title}</h2>
      {description ? <p className="empty-state__description">{description}</p> : null}
      {action ? <div className="empty-state__action">{action}</div> : null}
    </div>
  );
}
