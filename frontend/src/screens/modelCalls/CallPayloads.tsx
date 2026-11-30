import type { CallDetail } from '@/api/traces';
import { Disclosure } from '@/components/Disclosure';

import { PayloadBlock, TextBox } from './PayloadBlock';
import { conversationText, formatPayload, hasRedaction, rawJson, readRequest, type RequestMessage } from './storedPayload';

const CUT_NOTE = 'Only the first 2 MB was kept. The text stops where it was cut.';
const REDACTED_NOTE = 'Secrets were removed before this was stored. A [REDACTED:…] marker stands where one was.';

/** What to say under a block: that it was cut, and that secrets were taken out of it. */
function notesFor(value: unknown, cut: boolean): string[] {
  return [...(cut ? [CUT_NOTE] : []), ...(hasRedaction(value) ? [REDACTED_NOTE] : [])];
}

const ROLE_NAMES = new Map([
  ['system', 'System'],
  ['user', 'User'],
  ['assistant', 'Assistant'],
]);

function Messages({ messages }: { messages: readonly RequestMessage[] }) {
  return (
    <ol className="messages" aria-label="Messages sent">
      {messages.map(({ role, text }, index) => (
        <li key={index} className="messages__item">
          <span className="messages__role">{ROLE_NAMES.get(role) ?? role}</span>
          <TextBox text={text} />
        </li>
      ))}
    </ol>
  );
}

/** A value that is JSON, formatted, under its own heading. */
function JsonBlock({ title, value, cut = false }: { title: string; value: unknown; cut?: boolean }) {
  const text = formatPayload(value);
  return <PayloadBlock title={title} readable={{ view: <TextBox text={text} />, text }} notes={notesFor(value, cut)} />;
}

/** Heavy and optional, so it is not even drawn until it is asked for. */
function Optional({ summary, title, value }: { summary: string; title: string; value: unknown }) {
  if (value === null) return null;
  return (
    <Disclosure summary={summary}>
      <JsonBlock title={title} value={value} />
    </Disclosure>
  );
}

function Nothing({ children }: { children: string }) {
  return <p className="muted">{children}</p>;
}

/** What the call sent: the conversation as messages when it was stored in that shape, and what it was sent with. */
export function RequestSection({ detail }: { detail: CallDetail }) {
  const { request, truncated } = detail;
  const stored = truncated.request ? null : readRequest(request);

  return (
    <section className="call-section" aria-labelledby="call-request">
      <h2 id="call-request">Request</h2>
      {request === null ? <Nothing>No request was recorded for this call.</Nothing> : null}
      {request !== null && stored === null ? <JsonBlock title="Request as stored" value={request} cut={truncated.request} /> : null}
      {stored?.messages ? (
        <PayloadBlock
          title="Messages"
          readable={{ view: <Messages messages={stored.messages} />, text: conversationText(stored.messages) }}
          rawJson={() => formatPayload(request)}
          notes={notesFor(request, false)}
        />
      ) : null}
      {stored && !stored.messages ? <JsonBlock title="Request as stored" value={request} /> : null}
      {stored ? (
        <>
          <Optional summary="Output schema" title="Output schema" value={stored.outputSchema} />
          <Optional summary="Settings the call was made under" title="Settings" value={stored.providerConfig} />
          <Optional summary="Template variables" title="Template variables" value={stored.templateVariables} />
        </>
      ) : null}
    </section>
  );
}

/** What came back: the text as the model wrote it, and the data it was read into. */
export function ResponseSection({ detail }: { detail: CallDetail }) {
  const { raw_response: raw, parsed_response: parsed, truncated } = detail;

  return (
    <section className="call-section" aria-labelledby="call-response">
      <h2 id="call-response">Response</h2>
      {raw === null ? (
        <Nothing>No answer came back from the model.</Nothing>
      ) : (
        <PayloadBlock
          title="What the model answered"
          readable={{ view: <TextBox text={formatPayload(raw)} />, text: formatPayload(raw) }}
          rawJson={typeof raw === 'string' ? () => rawJson(raw) : undefined}
          notes={notesFor(raw, truncated.raw_response)}
        />
      )}
      {parsed === null ? (
        <Nothing>Nothing was read from the answer as data: it is prose, or it could not be read.</Nothing>
      ) : (
        <JsonBlock title="The answer read as data" value={parsed} cut={truncated.parsed_response} />
      )}
    </section>
  );
}
