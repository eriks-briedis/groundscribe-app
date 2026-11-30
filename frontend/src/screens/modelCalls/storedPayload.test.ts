import { describe, expect, it } from 'vitest';

import { storedRequest } from '@/test/traces';

import { conversationText, formatPayload, hasRedaction, rawJson, readRequest } from './storedPayload';

describe('reading a stored request', () => {
  it('takes the messages, the schema, the settings and the variables of a request that was stored whole', () => {
    const request = readRequest(storedRequest({ output_schema: { type: 'object' } }));

    expect(request?.messages).toEqual([
      { role: 'system', text: 'You write articles from sources.' },
      { role: 'user', text: 'Write about the retrieval suite.' },
    ]);
    expect(request?.outputSchema).toEqual({ type: 'object' });
    expect(request?.providerConfig).toMatchObject({ model: 'model-a' });
    expect(request?.templateVariables).toEqual({ topic: 'the retrieval suite' });
  });

  it('is nothing for a request that is a plain string, a list or nothing', () => {
    expect(readRequest('{"template_id": "draft.article", "mess')).toBeNull();
    expect(readRequest([1, 2])).toBeNull();
    expect(readRequest(null)).toBeNull();
  });

  it('has no conversation where the messages are missing, empty or not messages', () => {
    expect(readRequest({})?.messages).toBeNull();
    expect(readRequest({ messages: [] })?.messages).toBeNull();
    expect(readRequest({ messages: 'hello' })?.messages).toBeNull();
    expect(readRequest({ messages: [{ role: 'user', content: 'Hi.' }, 'stray'] })?.messages).toBeNull();
  });

  it('keeps a role it does not know as stored, and formats content that is not text', () => {
    const request = readRequest({ messages: [{ role: 'tool', content: { result: 6 } }, { content: 'No role.' }] });

    expect(request?.messages).toEqual([
      { role: 'tool', text: '{\n  "result": 6\n}' },
      { role: 'message', text: 'No role.' },
    ]);
  });

  it('writes the conversation out for copying, each message under its role', () => {
    expect(conversationText([{ role: 'system', text: 'Be brief.' }, { role: 'user', text: 'Hi.' }])).toBe('system:\nBe brief.\n\nuser:\nHi.');
  });
});

describe('showing a stored value', () => {
  it('shows text as it is and anything else as formatted JSON', () => {
    expect(formatPayload('plain')).toBe('plain');
    expect(formatPayload({ a: [1] })).toBe('{\n  "a": [\n    1\n  ]\n}');
  });

  it('quotes a text when it is asked for as JSON', () => {
    expect(rawJson('a "quoted" line\n')).toBe('"a \\"quoted\\" line\\n"');
  });
});

describe('finding where a secret was taken out', () => {
  it('sees a marker anywhere in a string, a list or an object', () => {
    expect(hasRedaction('Authorization: [REDACTED:bearer_token]')).toBe(true);
    expect(hasRedaction({ messages: [{ role: 'user', content: 'key [REDACTED:api_key] here' }] })).toBe(true);
  });

  it('sees nothing in text that only mentions the word', () => {
    expect(hasRedaction('This was redacted.')).toBe(false);
    expect(hasRedaction({ a: 1, b: [null, true] })).toBe(false);
  });
});
