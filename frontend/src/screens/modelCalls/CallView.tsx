import { getTrace, getTraceCall, type CallDetail, type OperationDetail, type TraceCall, type TraceScope } from '@/api/traces';
import { scopeKey } from '@/app/modelCallPlaces';
import { Loaded, useResource } from '@/app/resource';
import { usePageTitle } from '@/app/router';
import { Banner } from '@/ui/Banner';

import { absoluteTime } from '../shared/relativeTime';

import { OutcomeBadge } from './badges';
import { Breadcrumbs } from './Breadcrumbs';
import { RequestSection, ResponseSection } from './CallPayloads';
import { callName } from './callTree';
import { Facts, type Fact } from './Facts';
import { Missing } from './Missing';
import { RETRY_NAMES, formatCount, formatDuration, formatTokens, kindName } from './words';

function tokenFacts(call: TraceCall): Fact[] {
  return [
    { name: 'Tokens', value: formatTokens(call.input_tokens, call.output_tokens) },
    ...(call.cached_input_tokens === null ? [] : [{ name: 'Served from the cache', value: `${formatCount(call.cached_input_tokens)} of the input tokens` }]),
    ...(call.reasoning_tokens === null ? [] : [{ name: 'Spent reasoning', value: `${formatCount(call.reasoning_tokens)} of the output tokens` }]),
  ];
}

function facts(call: TraceCall): Fact[] {
  return [
    { name: 'Model', value: `${call.model} (${call.api_type})` },
    { name: 'Connection', value: call.connection_name ?? 'Removed since, or not saved' },
    { name: 'Prompt template', value: `${call.template_id}, version ${call.template_version}` },
    ...tokenFacts(call),
    { name: 'Started', value: absoluteTime(call.started_at) },
    { name: 'Took', value: call.duration_ms === null ? 'Not known' : formatDuration(call.duration_ms) },
    ...(call.retry_type === null ? [] : [{ name: 'Why it was made', value: RETRY_NAMES[call.retry_type] }]),
  ];
}

function Call({ scope, operation, detail }: { scope: TraceScope; operation: OperationDetail; detail: CallDetail }) {
  const { call } = detail;
  const number = operation.calls.findIndex(({ id }) => id === call.id) + 1;
  const name = number > 0 ? callName(number) : 'Call';
  const operationName = kindName(operation.kind);
  usePageTitle(`${name} of ${operationName} — model calls`);

  return (
    <>
      <Breadcrumbs scope={scope} operation={{ id: operation.id, name: operationName }} here={name} />
      <header className="screen-head">
        <h1 className="page-title">{name}</h1>
        <div>
          <OutcomeBadge outcome={call.outcome} />
        </div>
      </header>
      {call.error_message === null ? null : (
        <Banner tone="error" title="The call did not end well.">
          {call.error_message}
        </Banner>
      )}
      <Facts facts={facts(call)} />
      <RequestSection detail={detail} />
      <ResponseSection detail={detail} />
    </>
  );
}

/** One call: what it was, what was sent to the model, and what came back. */
export function CallView({ scope, operationId, callId }: { scope: TraceScope; operationId: string; callId: string }) {
  // The operation names the call and tells which one it is among its calls.
  const loaded = useResource(() => Promise.all([getTrace(scope, operationId), getTraceCall(scope, operationId, callId)]), [scopeKey(scope), operationId, callId]);

  if (loaded.errorStatus === 404) return <Missing scope={scope} sentence={loaded.error} />;
  return <Loaded resource={loaded}>{([operation, detail]) => <Call scope={scope} operation={operation} detail={detail} />}</Loaded>;
}
