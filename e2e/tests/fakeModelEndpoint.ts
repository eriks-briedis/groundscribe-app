/**
 * A tiny OpenAI-compatible endpoint for the specs that test a model
 * connection: Chat Completions (plain, under a JSON schema, and streamed) and
 * a model list. It answers from fixed text, so a test never needs a real model.
 *
 * In scripted mode it also plays the part of a model for a claim check: it
 * finds "6 of 10 tests passed" in the article's blocks, and judges a claim
 * that says 6 of 10 as supported and one that says 9 of 10 as contradicted.
 * It writes a draft too: a short article, in several pieces when streamed,
 * answers a comment's instruction with a rewritten passage, and answers notes
 * on the whole article with the article again, one paragraph at a time, the
 * last paragraph shortened, then a line `===NOTE===` and a sentence. And it plays
 * the editor of a review: a verdict, a summary and four notes, three of which quote
 * a passage of the article and one of which is about the article as a whole.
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
  messages?: { content?: string | { text?: string }[] }[];
  response_format?: { json_schema?: { schema?: Schema } };
}

const SENTENCE = '6 of 10 tests passed';

/** The title the scripted draft opens with, which the article's title follows, and the project's name too until the project is renamed. */
export const DRAFT_TITLE = 'Notes on a failed retrieval eval';

/** The scripted draft as a streamed answer arrives: pieces, a moment apart, so that it is still being written when the editor opens. */
const DRAFT_PIECES = [
  `# ${DRAFT_TITLE}\n\n`,
  'The headline pass rate hid the failure that mattered. ',
  'Every multi-hop question failed.\n\n',
  '[TODO: add the number of multi-hop questions]\n',
];

/** What the scripted editor says of the article, and what each of its four notes says. */
export const REVIEW_SUMMARY = 'The article makes its point, but it opens with the setup and hides what went wrong.';
/** What it says on a later round, when it has been told what it found before: that the article can be published. */
export const REVIEW_SUMMARY_LATER = 'The changes settled what mattered. The article can be published.';
export const REVIEW_NOTE_LATER = 'Trim the second sentence if you want a shorter opening.';
export const REVIEW_NOTE_BODIES = {
  clarity: 'Say who this article is for before the first figure.',
  language: 'Use the same word for the run each time.',
  style: 'Close on what the reader should do next.',
  structure: 'Open with what went wrong, not with the setup.',
} as const;

/** The line that ends the revised article and starts the model's note on it. */
const NOTE_MARKER = '===NOTE===';

/** The model's note after a revision. It writes a marker in code, as models do. */
export const REVISION_NOTE = 'Shortened the last paragraph as asked and left the rest as it was. Where a number is missing I would write `[TODO: the number]`.';

/** The words of the last paragraph that a scripted revision keeps. */
const REVISED_WORDS = 6;
const PIECE_PAUSE_MS = 700;

/** What the scripted editor writes for the instruction "Lead with what went wrong." */
export const LEAD_SENTENCE = 'Things went wrong when we moved the retrieval suite to the new index last week.';

/** The scripted editor shortens any other passage to its first words. */
const SHORTENED_WORDS = 4;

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

const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** What a scripted model answers: all at once, or in the pieces it is streamed in. */
type Answer = string | readonly string[];

async function streamText(response: ServerResponse, model: string, answer: Answer): Promise<void> {
  response.writeHead(200, { 'content-type': 'text/event-stream' });
  const chunk = (delta: object, finish: string | null) =>
    `data: ${JSON.stringify({ id: 'chatcmpl-1', object: 'chat.completion.chunk', model, choices: [{ index: 0, delta, finish_reason: finish }] })}\n\n`;
  const pieces = typeof answer === 'string' ? [answer] : answer;
  for (const [index, piece] of pieces.entries()) {
    if (index > 0) await pause(PIECE_PAUSE_MS);
    response.write(chunk(index === 0 ? { role: 'assistant', content: piece } : { content: piece }, null));
  }
  response.write(chunk({}, 'stop'));
  response.end('data: [DONE]\n\n');
}

/** Everything the writer's side said, as one text. */
function promptOf(body: ChatRequest): string {
  return (body.messages ?? [])
    .map(({ content }) => (typeof content === 'string' ? content : (content ?? []).map((part) => part.text ?? '').join('')))
    .join('\n');
}

/** The claim-finding call: the id of the block whose text holds the sentence, read from the prompt's `[id]` lines. */
function detectedClaims(prompt: string): string {
  const block = prompt
    .split('\n\n')
    .map((part) => /^\[([^\]\n]+)\]\n([\s\S]*)$/.exec(part.trim()))
    .find((found) => found?.[2]?.includes(SENTENCE));
  return JSON.stringify({ claims: block?.[1] ? [{ block_id: block[1], quote: SENTENCE }] : [] });
}

/** The judging call: one verdict for each claim, from the first passage shown under it. */
function judgedClaims(prompt: string): string {
  const verdicts = [...prompt.matchAll(/Claim (C\d+): ([^\n]*)\n([\s\S]*?)(?=\nClaim C\d+: |$)/g)].map(([, id, claim, passages]) => {
    const label = /\[(P\d+)\]/.exec(passages ?? '')?.[1] ?? null;
    const says = (claim ?? '').includes('9 of 10') ? 'contradicted' : (claim ?? '').includes('6 of 10') ? 'supported' : null;
    if (says === null || label === null) {
      return { claim: id, verdict: 'not_supported', passage: null, quote: null, reason: 'The sources do not say.', kind: 'factual' };
    }
    return { claim: id, verdict: says, passage: label, quote: SENTENCE, reason: `The passage reports ${SENTENCE}.`, kind: 'factual' };
  });
  return JSON.stringify({ verdicts });
}

/** The edit call: the passage between `<scope>` and `</scope>` rewritten as the first instruction asks, with a note and no other changes. */
function proposedEdit(prompt: string): string {
  const passage = /<scope>\n([\s\S]*?)\n<\/scope>/.exec(prompt)?.[1] ?? '';
  const instruction = /Instructions from the writer:\s+1\. ([^\n]*)/.exec(prompt)?.[1] ?? '';
  const replacement = instruction.startsWith('Lead with') ? LEAD_SENTENCE : `${passage.split(' ').slice(0, SHORTENED_WORDS).join(' ').replace(/[.,;]$/, '')}.`;
  return JSON.stringify({ replacement, note: 'Rewrote the passage as asked.', elsewhere: [] });
}

/** The article of the prompt again, a paragraph at a time, with the last one shortened, and the model's note after it. */
function revisedArticle(prompt: string): readonly string[] {
  const paragraphs = (/<article>\n([\s\S]*?)\n<\/article>/.exec(prompt)?.[1] ?? '').split(/\n\n+/).filter(Boolean);
  const last = paragraphs.pop() ?? '';
  const words = last.split(/\s+/);
  const shortened = words.length > REVISED_WORDS ? `${words.slice(0, REVISED_WORDS).join(' ').replace(/[.,;]$/, '')}.` : `${last} Nothing else changed.`;
  return [...paragraphs.map((paragraph) => `${paragraph}\n\n`), `${shortened}\n`, `\n${NOTE_MARKER}\n${REVISION_NOTE}`];
}

/** The first sentence of a paragraph, as it is written in the article. */
function firstSentence(paragraph: string): string {
  return /^.*?[.!?](?=\s|$)/s.exec(paragraph)?.[0] ?? paragraph;
}

/**
 * The review call: the article of the prompt, read as an editor would.
 *
 * It needs an article of at least three paragraphs under the heading. The clarity note quotes the first sentence of the
 * first paragraph, the language note the pass count if the article states it (else the first sentence of the second
 * paragraph), the style note the first sentence of the last paragraph, and the structure note is about the whole article.
 * The clarity and structure notes must be settled and the others could be left, so the verdict is "nearly_ready".
 *
 * Told of earlier rounds (its prompt has an `<earlier_rounds>` block) it says the article can be published: the verdict is
 * "ready", and its one note, about the first sentence of the second paragraph, could be left.
 */
function reviewedArticle(prompt: string): string {
  const article = /<article>\n([\s\S]*?)\n<\/article>/.exec(prompt)?.[1] ?? '';
  const paragraphs = article
    .split(/\n\n+/)
    .map((block) => block.trim())
    .filter((block) => block && !block.startsWith('#'));
  const first = paragraphs[0] ?? '';
  const last = paragraphs[paragraphs.length - 1] ?? '';
  const figure = article.includes(SENTENCE) ? SENTENCE : firstSentence(paragraphs[1] ?? first);
  const note = (kind: string, weight: 'must' | 'could', body: string, quote: string | null) => ({
    kind,
    weight,
    body,
    scope: quote === null ? 'article' : 'selection',
    quote: quote ?? '',
  });
  if (prompt.includes('<earlier_rounds>')) {
    return JSON.stringify({
      verdict: 'ready',
      summary: REVIEW_SUMMARY_LATER,
      notes: [note('cut', 'could', REVIEW_NOTE_LATER, firstSentence(paragraphs[1] ?? first))],
    });
  }
  return JSON.stringify({
    verdict: 'nearly_ready',
    summary: REVIEW_SUMMARY,
    notes: [
      note('clarity', 'must', REVIEW_NOTE_BODIES.clarity, firstSentence(first)),
      note('language', 'could', REVIEW_NOTE_BODIES.language, figure),
      note('style', 'could', REVIEW_NOTE_BODIES.style, firstSentence(last)),
      note('structure', 'must', REVIEW_NOTE_BODIES.structure, null),
    ],
  });
}

/** What a scripted model answers, or `null` for a call that is neither a check, a draft, an edit, a revision nor a review. */
function scriptedAnswer(body: ChatRequest): Answer | null {
  const prompt = promptOf(body);
  if (prompt.includes('hands it to you, their editor')) return reviewedArticle(prompt);
  if (prompt.includes('Write the first draft of a technical article')) return DRAFT_PIECES;
  if (prompt.includes('Revise the whole article so that it answers')) return revisedArticle(prompt);
  if (prompt.includes('Rewrite the marked passage')) return proposedEdit(prompt);
  const properties = body.response_format?.json_schema?.schema?.properties ?? {};
  if (properties.verdicts?.type === 'array' || prompt.includes('Choose one verdict')) return judgedClaims(prompt);
  if (prompt.includes('FACTUAL ASSERTIONS') || properties.claims?.type === 'array') return detectedClaims(prompt);
  return null;
}

async function chatCompletion(request: IncomingMessage, response: ServerResponse, scripted: boolean): Promise<void> {
  const body = JSON.parse(await readBody(request)) as ChatRequest;
  const model = body.model ?? MODEL_IDS[0] ?? '';
  const schema = body.response_format?.json_schema?.schema;
  const answer = (scripted ? scriptedAnswer(body) : null) ?? (schema ? answerToSchema(schema) : 'A short reply.');
  if (body.stream) {
    await streamText(response, model, answer);
    return;
  }
  const text = typeof answer === 'string' ? answer : answer.join('');
  sendJson(response, {
    id: 'chatcmpl-1',
    object: 'chat.completion',
    model,
    choices: [{ index: 0, message: { role: 'assistant', content: text }, finish_reason: 'stop' }],
    usage: { prompt_tokens: 5, completion_tokens: 3, total_tokens: 8 },
  });
}

export function startFakeModelEndpoint(port: number, { scripted = false }: { scripted?: boolean } = {}): Promise<Server> {
  const server = createServer((request, response) => {
    if (request.method === 'POST' && request.url === '/v1/chat/completions') {
      void chatCompletion(request, response, scripted);
    } else if (request.method === 'GET' && request.url === '/v1/models') {
      sendJson(response, { data: MODEL_IDS.map((id) => ({ id })) });
    } else {
      response.writeHead(404).end();
    }
  });
  return new Promise((resolve) => server.listen(port, '127.0.0.1', () => resolve(server)));
}
