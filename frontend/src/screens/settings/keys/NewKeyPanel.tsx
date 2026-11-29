/**
 * The key that was just made, shown once.
 *
 * The key arrives in the response that made it and is held only in this
 * screen's memory: leaving the page loses it, and the panel says so.
 */
import { useEffect, useRef } from 'react';

import type { CreatedAccessKey } from '@/api/accessKeys';
import { Button } from '@/ui/Button';

import { CopyBlock } from './CopyBlock';

/** The endpoint of this server, as the person reached it. */
function endpointUrl(): string {
  return `${window.location.origin}/mcp`;
}

/** A configuration that can be pasted as it is: the real address and the real key. */
function clientConfiguration(url: string, key: string): string {
  return JSON.stringify({ mcpServers: { groundscribe: { type: 'http', url, headers: { Authorization: `Bearer ${key}` } } } }, null, 2);
}

export function NewKeyPanel({ created, onDismiss }: { created: CreatedAccessKey; onDismiss: () => void }) {
  const url = endpointUrl();
  const panel = useRef<HTMLElement>(null);

  // The key is what the person came for and will not be shown again, so reading it starts here.
  useEffect(() => {
    panel.current?.focus();
  }, [created.id]);

  return (
    <section ref={panel} tabIndex={-1} className="card new-key" aria-labelledby="new-key-title">
      <h2 id="new-key-title">New access key: {created.name}</h2>
      <CopyBlock label="Key" text={created.key} buttonLabel="Copy key" copiedText="Key copied." />
      <p className="new-key__about">
        This key will not be shown again. Copy it now and keep it where the program that uses it
        keeps its secrets. If it is lost, revoke it and make another.
      </p>
      <CopyBlock label="Address to give a client" text={url} buttonLabel="Copy address" copiedText="Address copied." />
      <h3>Connect a client</h3>
      <p className="new-key__about">
        A client that reads a JSON configuration takes the address and an Authorization header.
        This one already holds the key.
      </p>
      <CopyBlock
        label="Configuration"
        text={clientConfiguration(url, created.key)}
        buttonLabel="Copy configuration"
        copiedText="Configuration copied."
      />
      <div>
        <Button variant="quiet" onClick={onDismiss}>
          Dismiss
        </Button>
      </div>
    </section>
  );
}
