import type { TraceScope } from '@/api/traces';
import { Link } from '@/app/router';

import { listPlace, operationPlace } from './places';

export interface BreadcrumbsProps {
  scope: TraceScope;
  /** The operation, when the page is inside one. */
  operation?: { id: string; name: string };
  /** The page itself, which is not a link. */
  here: string;
}

/** Where the page is, from the list of model calls down, with a link for each step above it. */
export function Breadcrumbs({ scope, operation, here }: BreadcrumbsProps) {
  return (
    <nav aria-label="Breadcrumb" className="crumbs">
      <ol>
        <li>
          <Link to={listPlace(scope)}>Model calls</Link>
        </li>
        {operation ? (
          <li>
            <Link to={operationPlace(scope, operation.id)}>{operation.name}</Link>
          </li>
        ) : null}
        <li aria-current="page">{here}</li>
      </ol>
    </nav>
  );
}
