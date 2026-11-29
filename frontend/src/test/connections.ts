/** Model connections, tests and reports as the backend answers with them. */
import type {
  ApiTypeOption,
  CheckName,
  CheckStatus,
  ConnectionCheck,
  ConnectionReport,
  ConnectionTest,
  ModelConnection,
} from '@/api/connections';

const MOMENT = '2026-03-01T10:00:00Z';

export const API_TYPES: ApiTypeOption[] = [
  { id: 'openai_compatible', label: 'OpenAI-compatible (custom endpoint)', base_url_hint: 'https://api.example.com/v1' },
  { id: 'anthropic', label: 'Anthropic', base_url_hint: 'https://api.example.com' },
  { id: 'ollama', label: 'Ollama', base_url_hint: 'http://localhost:11434' },
];

const CHECK_NAMES: CheckName[] = ['reachable', 'completion', 'structured_output', 'streaming', 'model_list'];

export function check(name: CheckName, status: CheckStatus, overrides: Partial<ConnectionCheck> = {}): ConnectionCheck {
  return {
    name,
    status,
    detail: `Detail of ${name}.`,
    needed_for: `Needed for ${name}.`,
    duration_ms: 120,
    ...overrides,
  };
}

/** A report whose five checks all end as `statuses` says (in order), or all work. */
export function report(
  overrides: Partial<ConnectionReport> = {},
  statuses: readonly CheckStatus[] = ['works', 'works', 'works', 'works', 'works'],
): ConnectionReport {
  return {
    model: 'example-model',
    checks: CHECK_NAMES.map((name, index) => check(name, statuses[index] ?? 'works')),
    usable: true,
    structured_output_mode: 'native_schema',
    structured_output_attempts: [],
    streaming: true,
    notes: [],
    model_calls: 3,
    total_ms: 900,
    ...overrides,
  };
}

export function connection(overrides: Partial<ModelConnection> = {}): ModelConnection {
  return {
    id: 'c-1',
    name: 'Local model',
    api_type: 'openai_compatible',
    base_url: 'https://api.example.com/v1',
    model: 'example-model',
    has_api_key: false,
    structured_output_mode: null,
    streaming: null,
    tested_at: null,
    test_report: null,
    created_at: MOMENT,
    updated_at: MOMENT,
    ...overrides,
  };
}

export function testAnswer(overrides: Partial<ConnectionTest> = {}): ConnectionTest {
  return { test_id: 'test-1', report: report(), model_ids: [], ...overrides };
}

/** A 422 as the backend words it for one input: the sentence and the field it is about. */
export function fieldRefusal(field: string, detail: string): Response {
  return new Response(JSON.stringify({ detail, field }), {
    status: 422,
    headers: { 'content-type': 'application/json' },
  });
}
