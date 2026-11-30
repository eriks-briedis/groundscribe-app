/**
 * Reading what a call stored, which the contract can only call "a value".
 *
 * A request is an object of known fields when it was recorded whole. An older row, or a payload that was cut at 2 MB,
 * may be a plain string or lack any of them, so every part is looked for and none is assumed: what cannot be read as
 * the known shape is shown as the text or JSON it is. This is the one place that looks inside a stored value.
 */

export interface RequestMessage {
  /** As stored: `system`, `user`, `assistant`, or whatever else a later version records. */
  role: string;
  text: string;
}

export interface StoredRequest {
  /** The conversation, or `null` when the request has none that can be shown as one. */
  messages: readonly RequestMessage[] | null;
  outputSchema: unknown;
  providerConfig: unknown;
  templateVariables: unknown;
}

const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === 'object' && value !== null && !Array.isArray(value);

/** A value as readable JSON, or the text itself when it is text. */
export function formatPayload(value: unknown): string {
  if (typeof value === 'string') return value;
  return JSON.stringify(value, null, 2) ?? String(value);
}

/** A value as the JSON it was stored as: a text is quoted. */
export function rawJson(value: unknown): string {
  return JSON.stringify(value) ?? String(value);
}

function messageOf(value: unknown): RequestMessage | null {
  if (!isRecord(value)) return null;
  const { role, content } = value;
  return { role: typeof role === 'string' ? role : 'message', text: typeof content === 'string' ? content : formatPayload(content) };
}

function messagesOf(value: unknown): readonly RequestMessage[] | null {
  if (!Array.isArray(value) || value.length === 0) return null;
  const messages = value.map(messageOf);
  return messages.every((message) => message !== null) ? messages : null;
}

/** The request as an object of the known fields, or `null` when it is anything else. */
export function readRequest(value: unknown): StoredRequest | null {
  if (!isRecord(value)) return null;
  return {
    messages: messagesOf(value.messages),
    outputSchema: value.output_schema ?? null,
    providerConfig: value.provider_config ?? null,
    templateVariables: value.template_variables ?? null,
  };
}

/** The conversation as one text, for Copy. */
export function conversationText(messages: readonly RequestMessage[]): string {
  return messages.map(({ role, text }) => `${role}:\n${text}`).join('\n\n');
}

const MARKER = /\[REDACTED:[^\]\n]{0,80}\]/;

/** Whether a stored value holds a marker where a secret was removed before it was stored. */
export function hasRedaction(value: unknown): boolean {
  if (typeof value === 'string') return MARKER.test(value);
  if (Array.isArray(value)) return value.some(hasRedaction);
  if (isRecord(value)) return Object.values(value).some(hasRedaction);
  return false;
}
