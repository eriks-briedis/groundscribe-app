/** Operations and calls as the traces routes answer with them. */
import type { CallDetail, OperationDetail, OperationSummary, TraceCall } from '@/api/traces';

const MOMENT = '2026-03-01T10:00:00Z';

export const operation = (overrides: Partial<OperationSummary> = {}): OperationSummary => ({
  id: 'op-1',
  kind: 'draft_article',
  status: 'succeeded',
  project_id: 'p-1',
  article_id: 'a-1',
  job_id: 'job-1',
  started_at: MOMENT,
  completed_at: '2026-03-01T10:00:12Z',
  duration_ms: 12_400,
  call_count: 1,
  failed_call_count: 0,
  input_tokens: 18_203,
  output_tokens: 1_112,
  error: null,
  ...overrides,
});

export const call = (overrides: Partial<TraceCall> = {}): TraceCall => ({
  id: 'call-1',
  parent_call_id: null,
  attempt_ordinal: 1,
  retry_type: null,
  outcome: 'accepted',
  api_type: 'openai_chat',
  model: 'model-a',
  connection_name: 'Main connection',
  template_id: 'draft.article',
  template_version: '3',
  input_tokens: 18_203,
  output_tokens: 1_112,
  cached_input_tokens: null,
  reasoning_tokens: null,
  started_at: MOMENT,
  completed_at: '2026-03-01T10:00:12Z',
  duration_ms: 12_400,
  error_message: null,
  has_request: true,
  has_raw_response: true,
  has_parsed_response: false,
  ...overrides,
});

export const operationWithCalls = (calls: TraceCall[], overrides: Partial<OperationSummary> = {}): OperationDetail => ({
  ...operation({ call_count: calls.length, failed_call_count: calls.filter(({ outcome }) => outcome !== 'accepted').length, ...overrides }),
  calls,
});

/** What the model was sent: the shape the application stores for every API type. */
export const storedRequest = (overrides: Record<string, unknown> = {}) => ({
  template_id: 'draft.article',
  template_version: '3',
  rendered_prompt: 'Write about the retrieval suite.',
  template_variables: { topic: 'the retrieval suite' },
  messages: [
    { role: 'system', content: 'You write articles from sources.' },
    { role: 'user', content: 'Write about the retrieval suite.' },
  ],
  output_schema: null,
  output_schema_version: null,
  provider_config: { provider: 'openai_chat', model: 'model-a', max_output_tokens: 4096 },
  redacted: true,
  ...overrides,
});

export const callDetail = (overrides: Partial<CallDetail> = {}): CallDetail => ({
  call: call(),
  request: storedRequest(),
  raw_response: 'The suite passed 6 of 10 tests.',
  parsed_response: null,
  truncated: { request: false, raw_response: false, parsed_response: false },
  ...overrides,
});
