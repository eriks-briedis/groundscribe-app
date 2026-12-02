// A fake OpenAI-compatible model endpoint for the README screenshots, in the manner of
// e2e/tests/fakeModelEndpoint.ts: it answers from fixed text and never calls a real model.
// Its drafts, claim verdicts, edits and review are written for the demo project in demo.mjs.
//
//   node fake-model.mjs [port]
import { createServer } from 'node:http';
import { DRAFT_1, DRAFT_2, DRAFT_3 } from './demo.mjs';

const MODEL_IDS = ['example-model', 'other-model'];
const pause = (ms) => new Promise((r) => setTimeout(r, ms));

const promptOf = (body) =>
  (body.messages ?? []).map(({ content }) => (typeof content === 'string' ? content : (content ?? []).map((p) => p.text ?? '').join(''))).join('\n');

const CLAIM_QUOTES = [
  '8 of 12 tests passed',
  'All four failures were multi-hop questions',
  'Every single-hop question passed',
  'The median latency fell to 310 ms per query',
  'The index holds about 120,000 chunks',
  'We raised the candidate pool from 20 to 40',
  'The reranker still keeps the top 8 passages for the prompt',
  'the reranker adds about 95 ms to each query',
  'The reranker was trained on 2 million query pairs',
  '10 of 12 tests passed',
  'The median latency rose to 507 ms per query',
];

function detectedClaims(prompt) {
  const claims = [];
  for (const part of prompt.split('\n\n')) {
    const m = /^\[([^\]\n]+)\]\n([\s\S]*)$/.exec(part.trim());
    if (!m) continue;
    for (const quote of CLAIM_QUOTES) if (m[2].includes(quote)) claims.push({ block_id: m[1], quote });
  }
  return JSON.stringify({ claims });
}

// What the sources say about each claim, if anything: [pattern, verdict, candidate quotes, reason].
const RULES = [
  [/8 of 12 tests passed/, 'supported', ['8 of 12 tests passed'], 'The run notes report 8 of 12 tests passed on the new index.'],
  [/All four failures were multi-hop/, 'supported', ['All four failures are multi-hop questions that need two documents'], 'The run notes name the four failures and say all of them are multi-hop questions.'],
  [/Every single-hop question passed/, 'supported', ['All eight single-hop questions passed'], 'The run notes say all eight single-hop questions passed.'],
  [/median latency fell to 310 ms/i, 'contradicted', ['Median latency was 412 ms per query, up from 380 ms on the old index'], 'The run notes give a median latency of 412 ms for this run, up from 380 ms, not 310 ms.'],
  [/candidate pool from 20 to 40/, 'supported', ['The candidate pool was raised from 20 to 40'], 'The design notes say the candidate pool was raised from 20 to 40.'],
  [/keeps the top 8/, 'supported', ['keeps the top 8 for the prompt'], 'The design notes say the reranker keeps the top 8 for the prompt.'],
  [/adds about 95 ms/, 'supported', ['the reranker adds about 95 ms per query at a pool of 40'], 'The design notes give the cost as about 95 ms per query at a pool of 40.'],
  [/10 of 12 tests passed/, 'supported', ['10 of 12 tests passed'], 'The run notes report 10 of 12 tests passed on the second run.'],
  [/median latency rose to 507 ms/i, 'supported', ['Median latency was 507 ms per query'], 'The run notes give a median latency of 507 ms for the second run.'],
];

function judgedClaims(prompt) {
  const sections = prompt.split(/\n(?=Claim C\d+: )/).filter((s) => /^Claim C\d+: /.test(s));
  const verdicts = sections.map((section) => {
    const [, id, text] = /^Claim (C\d+): ([^\n]*)/.exec(section);
    const passages = [...section.matchAll(/\[(P\d+)\] [^\n]*\n([\s\S]*?)(?=\n\[P\d+\] |\nClaim C\d+: |$)/g)].map((m) => ({ label: m[1], text: m[2] }));
    const rule = RULES.find(([pattern]) => pattern.test(text));
    if (rule) {
      const [, verdict, quotes, reason] = rule;
      for (const quote of quotes) {
        const found = passages.find((p) => p.text.includes(quote));
        if (found) return { claim: id, verdict, passage: found.label, quote, reason, kind: 'factual' };
      }
    }
    return { claim: id, verdict: 'not_supported', passage: null, quote: null, reason: 'The sources do not say. Nothing in them gives this figure.', kind: 'factual' };
  });
  return JSON.stringify({ verdicts });
}

const EDITS = [
  [/^Lead with what went wrong/, () => 'Last week our retrieval suite failed on the new index, and the headline pass rate hid it'],
  [/latency/i, (passage) => passage.replace('fell to 310 ms', 'rose to 412 ms')],
];

function proposedEdit(prompt) {
  const passage = /<scope>\n([\s\S]*?)\n<\/scope>/.exec(prompt)?.[1] ?? '';
  const instruction = /Instructions from the writer:\s+1\. ([^\n]*)/.exec(prompt)?.[1] ?? '';
  const rule = EDITS.find(([pattern]) => pattern.test(instruction));
  const replacement = rule ? rule[1](passage) : passage;
  const note = rule && /latency/i.test(instruction) ? 'Changed the figure to the one in the run notes.' : 'Moved the failure to the front and kept the rest of the sentence.';
  return JSON.stringify({ replacement, note, elsewhere: [] });
}

function reviewedArticle(prompt) {
  const article = /<article>\n([\s\S]*?)\n<\/article>/.exec(prompt)?.[1] ?? '';
  const note = (kind, weight, body, quote) => ({ kind, weight, body, scope: quote ? 'selection' : 'article', quote: quote && article.includes(quote) ? quote : '' });
  return JSON.stringify({
    verdict: 'nearly_ready',
    summary:
      'The article has a clear point and a plain voice. It opens on the setup instead of the failure, so the main finding comes late.',
    notes: [
      note('structure', 'must', 'Open with what went wrong, not with the setup.', null),
      note('clarity', 'must', 'Say which number the headline number is.', 'The headline number looked acceptable'),
      note('language', 'could', 'Say what a multi-hop question is at its first use.', 'the kind that need two documents to answer'),
      note('cut', 'could', 'This hedge repeats the point of the section.', 'I read the run as a retrieval problem rather than a model problem'),
    ],
  });
}

function draftFor(prompt) {
  const text = /<pointers>\n([\s\S]*?)\n<\/pointers>/.exec(prompt)?.[1] ?? '';
  if (/checklist/i.test(text)) return DRAFT_3;
  if (/reranker/i.test(text)) return DRAFT_2;
  return DRAFT_1;
}

function scripted(body) {
  const prompt = promptOf(body);
  if (prompt.includes('hands it to you, their editor')) return reviewedArticle(prompt);
  if (prompt.includes('Write the first draft of a technical article')) return draftFor(prompt).split(/(?<=\n\n)/);
  if (prompt.includes('Rewrite the marked passage')) return proposedEdit(prompt);
  const props = body.response_format?.json_schema?.schema?.properties ?? {};
  if (props.verdicts?.type === 'array' || prompt.includes('Choose one verdict')) return judgedClaims(prompt);
  if (prompt.includes('FACTUAL ASSERTIONS') || props.claims?.type === 'array') return detectedClaims(prompt);
  return null;
}

function resolved(property, schema) {
  const name = property.$ref?.split('/').pop();
  return (name && schema.$defs?.[name]) || property;
}
function valueFor(property) {
  if (property.enum && property.enum.length > 0) return property.enum[0];
  if (property.type === 'boolean') return true;
  if (property.type === 'number' || property.type === 'integer') return 1;
  return 'ok';
}
function answerToSchema(schema) {
  return JSON.stringify(Object.fromEntries(Object.entries(schema.properties ?? {}).map(([n, p]) => [n, valueFor(resolved(p, schema))])));
}

async function readBody(req) {
  let body = '';
  for await (const chunk of req) body += chunk;
  return body;
}

const send = (res, body) => { res.writeHead(200, { 'content-type': 'application/json' }); res.end(JSON.stringify(body)); };

async function chat(req, res) {
  const body = JSON.parse(await readBody(req));
  const model = body.model ?? MODEL_IDS[0];
  const schema = body.response_format?.json_schema?.schema;
  const answer = scripted(body) ?? (schema ? answerToSchema(schema) : 'A short reply.');
  if (body.stream) {
    res.writeHead(200, { 'content-type': 'text/event-stream' });
    const chunk = (delta, finish) => `data: ${JSON.stringify({ id: 'chatcmpl-1', object: 'chat.completion.chunk', model, choices: [{ index: 0, delta, finish_reason: finish }] })}\n\n`;
    const pieces = typeof answer === 'string' ? [answer] : answer;
    for (const [i, piece] of pieces.entries()) {
      if (i > 0) await pause(250);
      res.write(chunk(i === 0 ? { role: 'assistant', content: piece } : { content: piece }, null));
    }
    res.write(chunk({}, 'stop'));
    const full = pieces.join('');
    const prompt = Math.round(promptOf(body).length / 4);
    const completion = Math.round(full.split(/\s+/).length * 1.3);
    res.write(`data: ${JSON.stringify({ id: 'chatcmpl-1', object: 'chat.completion.chunk', model, choices: [], usage: { prompt_tokens: prompt, completion_tokens: completion, total_tokens: prompt + completion } })}\n\n`);
    res.end('data: [DONE]\n\n');
    return;
  }
  const text = typeof answer === 'string' ? answer : answer.join('');
  const words = Math.max(3, Math.round(text.split(/\s+/).length * 1.3));
  send(res, { id: 'chatcmpl-1', object: 'chat.completion', model, choices: [{ index: 0, message: { role: 'assistant', content: text }, finish_reason: 'stop' }], usage: { prompt_tokens: Math.round(promptOf(body).length / 4), completion_tokens: words, total_tokens: Math.round(promptOf(body).length / 4) + words } });
}

export function startFakeModel(port) {
  const server = createServer((req, res) => {
    if (req.method === 'POST' && req.url === '/v1/chat/completions') void chat(req, res);
    else if (req.method === 'GET' && req.url === '/v1/models') send(res, { data: MODEL_IDS.map((id) => ({ id })) });
    else res.writeHead(404).end();
  });
  return new Promise((resolve) => server.listen(port, '127.0.0.1', () => resolve(server)));
}

if (import.meta.url === `file://${process.argv[1]}`) {
  await startFakeModel(Number(process.argv[2] ?? 8171));
  console.log('fake model up');
}
