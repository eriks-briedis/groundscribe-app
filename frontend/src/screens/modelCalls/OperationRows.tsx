import type { OperationSummary, TraceScope } from '@/api/traces';
import { operationPlace } from '@/app/modelCallPlaces';
import { Link } from '@/app/router';
import { Table } from '@/ui/Table';
import { useWindowWidth } from '@/ui/useWindowWidth';

import { RelativeTime } from '../shared/RelativeTime';

import { StatusBadge } from './badges';
import { useKeptArticle } from './useKeptArticle';
import { formatCalls, formatDuration, formatTokens, kindName, statusOf, stoppedByTheWriter } from './words';

export interface OperationRowsProps {
  scope: TraceScope;
  operations: readonly OperationSummary[];
  /** What an operation belonged to, in words: its project in a list that spans them, its article in a project's; `null` where the list says nothing of it. */
  belongsTo: ((operation: OperationSummary) => string | null) | null;
}

function took(operation: OperationSummary): string {
  if (operation.duration_ms !== null) return formatDuration(operation.duration_ms);
  return operation.status === 'running' ? 'Running' : 'Not known';
}

function Name({ scope, operation, belongsTo }: { scope: TraceScope; operation: OperationSummary; belongsTo: string | null }) {
  const articleId = useKeptArticle(scope);
  return (
    <>
      <Link to={operationPlace(scope, operation.id, articleId)} className="operation__name">
        {kindName(operation.kind)}
      </Link>
      {belongsTo === null ? null : <span className="operation__belongs">{belongsTo}</span>}
    </>
  );
}

function Result({ operation }: { operation: OperationSummary }) {
  return (
    <>
      <StatusBadge status={statusOf(operation)} />
      {operation.error === null || stoppedByTheWriter(operation) ? null : <span className="operation__error">{operation.error}</span>}
    </>
  );
}

function OperationTable({ scope, operations, belongsTo }: OperationRowsProps) {
  return (
    <Table caption="Model calls" minWidth={640}>
      <thead>
        <tr>
          <th scope="col">What</th>
          <th scope="col">Started</th>
          <th scope="col">Took</th>
          <th scope="col">Calls</th>
          <th scope="col">Tokens</th>
          <th scope="col">Result</th>
        </tr>
      </thead>
      <tbody>
        {operations.map((operation, index) => (
          <tr key={operation.id} data-row={index}>
            <td>
              <Name scope={scope} operation={operation} belongsTo={belongsTo?.(operation) ?? null} />
            </td>
            <td>
              <RelativeTime at={operation.started_at} />
            </td>
            <td>{took(operation)}</td>
            <td>{formatCalls(operation.call_count, operation.failed_call_count)}</td>
            <td>{formatTokens(operation.input_tokens, operation.output_tokens)}</td>
            <td>
              <div className="operation__result">
                <Result operation={operation} />
              </div>
            </td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

function Cards({ scope, operations, belongsTo }: OperationRowsProps) {
  return (
    <ul className="operation-cards" aria-label="Model calls">
      {operations.map((operation, index) => (
        <li key={operation.id} className="card operation-card" data-row={index}>
          <div className="operation-card__head">
            <Name scope={scope} operation={operation} belongsTo={belongsTo?.(operation) ?? null} />
          </div>
          <div className="operation__result">
            <Result operation={operation} />
          </div>
          <p className="muted">
            Started <RelativeTime at={operation.started_at} /> · {took(operation)}
          </p>
          <p className="muted">
            {formatCalls(operation.call_count, operation.failed_call_count)} · {formatTokens(operation.input_tokens, operation.output_tokens)}
          </p>
        </li>
      ))}
    </ul>
  );
}

/** One row for each operation: a table, or at a phone's width a stack of cards. */
export function OperationRows(props: OperationRowsProps) {
  return useWindowWidth() === 'phone' ? <Cards {...props} /> : <OperationTable {...props} />;
}
