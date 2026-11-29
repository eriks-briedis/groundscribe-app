/**
 * A tiny OpenAI-compatible endpoint for the specs that test a model
 * connection: Chat Completions (plain, under a JSON schema, and streamed) and
 * a model list. It answers from fixed text, so a test never needs a real model.
 */
import { createServer, type IncomingMessage, type Server, type ServerResponse } from 'node:http';

export const MODEL_IDS = ['example-model', 'other-model'];

interface SchemaProperty {
  type?: string;
  enum?: unknown[];
  $ref?: string;
}

interface Schema {
  properties?: Record<string, SchemaProperty>;
  $defs?: Record<string, SchemaProperty>;
}

interface ChatRequest {
  model?: string;
  stream?: boolean;
  response_format?: { json_schema?: { schema?: Schema } };
}

/** A property that points at a definition (an enum, usually) is read from the definition. */
function resolved(property: SchemaProperty, schema: Schema): SchemaProperty {
  const name = property.$ref?.split('/').pop();
  return (name && schema.$defs?.[name]) || property;
}

function valueFor(property: SchemaProperty): unknown {
  if (property.enum && property.enum.length > 0) return property.enum[0];
  if (property.type === 'boolean') return true;
  if (property.type === 'number' || property.type === 'integer') return 1;
  return 'ok';
}

/** An object with a value for every property the request's schema names. */
function answerToSchema(schema: Schema): string {
  const entries = Object.entries(schema.properties ?? {});
  return JSON.stringify(Object.fromEntries(entries.map(([name, property]) => [name, valueFor(resolved(property, schema))])));
}

function readBody(request: IncomingMessage): Promise<string> {
  return new Promise((resolve) => {
    let body = '';
    request.on('data', (chunk: Buffer) => (body += chunk.toString()));
    request.on('end', () => resolve(body));
  });
}

function sendJson(response: ServerResponse, body: unknown): void {
  response.writeHead(200, { 'content-type': 'application/json' });
  response.end(JSON.stringify(body));
}

function streamText(response: ServerResponse, model: string, text: string): void {
  response.writeHead(200, { 'content-type': 'text/event-stream' });
  const chunk = (delta: object, finish: string | null) =>
    `data: ${JSON.stringify({ id: 'chatcmpl-1', object: 'chat.completion.chunk', model, choices: [{ index: 0, delta, finish_reason: finish }] })}\n\n`;
  response.write(chunk({ role: 'assistant', content: text }, null));
  response.write(chunk({}, 'stop'));
  response.end('data: [DONE]\n\n');
}

async function chatCompletion(request: IncomingMessage, response: ServerResponse): Promise<void> {
  const body = JSON.parse(await readBody(request)) as ChatRequest;
  const model = body.model ?? MODEL_IDS[0] ?? '';
  const schema = body.response_format?.json_schema?.schema;
  const text = schema ? answerToSchema(schema) : 'A short reply.';
  if (body.stream) {
    streamText(response, model, text);
    return;
  }
  sendJson(response, {
    id: 'chatcmpl-1',
    object: 'chat.completion',
    model,
    choices: [{ index: 0, message: { role: 'assistant', content: text }, finish_reason: 'stop' }],
    usage: { prompt_tokens: 5, completion_tokens: 3, total_tokens: 8 },
  });
}

export function startFakeModelEndpoint(port: number): Promise<Server> {
  const server = createServer((request, response) => {
    if (request.method === 'POST' && request.url === '/v1/chat/completions') {
      void chatCompletion(request, response);
    } else if (request.method === 'GET' && request.url === '/v1/models') {
      sendJson(response, { data: MODEL_IDS.map((id) => ({ id })) });
    } else {
      response.writeHead(404).end();
    }
  });
  return new Promise((resolve) => server.listen(port, '127.0.0.1', () => resolve(server)));
}
