import { getTrace, type OperationDetail, type TraceScope } from '@/api/traces';
import { callPlace, scopeKey } from '@/app/modelCallPlaces';
import { Loaded, useResource } from '@/app/resource';
import { Link, usePageTitle } from '@/app/router';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';

import { absoluteTime } from '../shared/relativeTime';

import { OutcomeBadge, StatusBadge } from './badges';
import { Breadcrumbs } from './Breadcrumbs';
import { callName, callTree, type CallNode } from './callTree';
import { Facts, type Fact } from './Facts';
import { Missing } from './Missing';
import { useKeptArticle } from './useKeptArticle';
import { RETRY_NAMES, formatCalls, formatCount, formatDuration, formatTokens, kindName, statusOf, stoppedByTheWriter } from './words';

function CallItem({ scope, operationId, node }: { scope: TraceScope; operationId: string; node: CallNode }) {
  const { call } = node;
  const articleId = useKeptArticle(scope);
  const parts = [
    formatTokens(call.input_tokens, call.output_tokens),
    call.cached_input_tokens === null ? null : `${formatCount(call.cached_input_tokens)} of the input cached`,
    call.reasoning_tokens === null ? null : `${formatCount(call.reasoning_tokens)} of the output spent reasoning`,
    call.duration_ms === null ? null : formatDuration(call.duration_ms),
  ].filter((part) => part !== null);

  return (
    <li>
      <article className="call-item" aria-labelledby={`call-${call.id}`}>
        <div className="call-item__head">
          <h3 id={`call-${call.id}`}>
            <Link to={callPlace(scope, operationId, call.id, articleId)}>{callName(node.number)}</Link>
          </h3>
          <OutcomeBadge outcome={call.outcome} />
          {call.retry_type === null ? null : <span className="muted">{RETRY_NAMES[call.retry_type]}</span>}
        </div>
        <p className="muted">
          {call.model} · {call.connection_name ?? 'connection removed or not saved'} · {call.template_id} {call.template_version}
        </p>
        <p>{parts.join(' · ')}</p>
        {call.error_message === null ? null : <p className="failure">{call.error_message}</p>}
      </article>
      {node.retries.length > 0 ? (
        <ol className="timeline timeline--retries" aria-label={`Calls made because ${callName(node.number)} failed`}>
          {node.retries.map((retry) => (
            <CallItem key={retry.call.id} scope={scope} operationId={operationId} node={retry} />
          ))}
        </ol>
      ) : null}
    </li>
  );
}

function facts(operation: OperationDetail): Fact[] {
  return [
    { name: 'Started', value: absoluteTime(operation.started_at) },
    { name: 'Took', value: operation.duration_ms === null ? (operation.status === 'running' ? 'Still running' : 'Not known') : formatDuration(operation.duration_ms) },
    { name: 'Calls', value: formatCalls(operation.call_count, operation.failed_call_count) },
    { name: 'Tokens', value: formatTokens(operation.input_tokens, operation.output_tokens) },
  ];
}

function Operation({ scope, operation, reload }: { scope: TraceScope; operation: OperationDetail; reload: () => void }) {
  const name = kindName(operation.kind);
  usePageTitle(`${name} — model calls`);
  const timeline = callTree(operation.calls);

  return (
    <>
      <Breadcrumbs scope={scope} here={name} />
      <header className="screen-head">
        <h1 className="page-title">{name}</h1>
        <div>
          <StatusBadge status={statusOf(operation)} />
        </div>
      </header>
      {operation.error === null || stoppedByTheWriter(operation) ? null : (
        <Banner tone="error" title="It stopped with an error.">
          {operation.error}
        </Banner>
      )}
      <Facts facts={facts(operation)} />
      {operation.status === 'running' ? (
        <p className="muted trace-tools">
          It is still running, so calls may be added. <Button variant="secondary" size="sm" onClick={reload}>Refresh</Button>
        </p>
      ) : null}
      <section className="call-section" aria-labelledby="operation-calls">
        <h2 id="operation-calls">Calls</h2>
        {timeline.length === 0 ? (
          <p className="muted">No calls were recorded for this operation.</p>
        ) : (
          <>
            <p className="muted">Open a call to read what was sent to the model and what came back.</p>
            <ol className="timeline">
              {timeline.map((node) => (
                <CallItem key={node.call.id} scope={scope} operationId={operation.id} node={node} />
              ))}
            </ol>
          </>
        )}
      </section>
    </>
  );
}

/** One operation with its calls as a timeline, a retry under the call it retries. */
export function OperationView({ scope, operationId }: { scope: TraceScope; operationId: string }) {
  const loaded = useResource(() => getTrace(scope, operationId), [scopeKey(scope), operationId]);

  if (loaded.errorStatus === 404) return <Missing scope={scope} sentence={loaded.error} />;
  return <Loaded resource={loaded}>{(operation) => <Operation scope={scope} operation={operation} reload={loaded.reload} />}</Loaded>;
}
