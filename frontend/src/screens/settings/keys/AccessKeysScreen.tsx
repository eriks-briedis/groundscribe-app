import { useState } from 'react';

import { listAccessKeys, revokeAccessKey, type AccessKey, type CreatedAccessKey } from '@/api/accessKeys';
import { SettingsLayout } from '@/app/layouts';
import { Loaded, useResource } from '@/app/resource';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';

import { ConfirmDialog } from '../../shared/ConfirmDialog';
import { RelativeTime } from '../../shared/RelativeTime';

import { CreateAccessKeyForm } from './CreateAccessKeyForm';
import { NewKeyPanel } from './NewKeyPanel';

import '../../shared/screen.css';
import './keys.css';

function AccessKeysAside() {
  return (
    <>
      <section className="card aside-card">
        <h2>What a key can do</h2>
        <ul>
          <li>List your projects and read the sources in them</li>
          <li>Make a project</li>
          <li>Add a source, or a new revision of one</li>
        </ul>
      </section>
      <section className="card aside-card">
        <h2>What it cannot do</h2>
        <ul>
          <li>Read or change an article, a claim or a comment</li>
          <li>Reach your model connection or any account</li>
          <li>Delete anything</li>
          <li>Sign in to the web app or use any other part of its API</li>
        </ul>
      </section>
    </>
  );
}

function AccessKeyRow({ accessKey, onRevoke }: { accessKey: AccessKey; onRevoke: (accessKey: AccessKey) => void }) {
  return (
    <li>
      <div className="key-list__about">
        <span className="key-list__name">{accessKey.name}</span>
        <span className="key-list__times">
          <span className="mono">{accessKey.prefix}…</span> · Created <RelativeTime at={accessKey.created_at} /> ·{' '}
          {accessKey.last_used_at === null ? (
            'Never used'
          ) : (
            <>
              Last used <RelativeTime at={accessKey.last_used_at} />
            </>
          )}
        </span>
      </div>
      <Button variant="secondary" aria-label={`Revoke ${accessKey.name}`} onClick={() => onRevoke(accessKey)}>
        Revoke
      </Button>
    </li>
  );
}

export function AccessKeysScreen() {
  const keys = useResource(listAccessKeys, []);
  const [created, setCreated] = useState<CreatedAccessKey | null>(null);
  const [revoking, setRevoking] = useState<AccessKey | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const showCreated = (key: CreatedAccessKey) => {
    setNotice(null);
    setCreated(key);
    keys.reload();
  };

  const revoke = async (accessKey: AccessKey) => {
    await revokeAccessKey(accessKey.id);
    setRevoking(null);
    if (created?.id === accessKey.id) setCreated(null);
    setNotice(`Revoked ${accessKey.name}. A program that uses it is refused from now on.`);
    keys.reload();
  };

  return (
    <SettingsLayout aside={<AccessKeysAside />}>
      <header className="screen-head">
        <h1 className="page-title">Access keys</h1>
        <p className="screen-lead">
          An access key lets a program you run, such as a coding assistant, add sources to your
          projects. A key is shown once, when you make it. Changing your password does not revoke
          your keys: revoke a key here when you no longer trust it.
        </p>
      </header>
      <CreateAccessKeyForm onCreated={showCreated} />
      {created ? <NewKeyPanel created={created} onDismiss={() => setCreated(null)} /> : null}
      {notice ? (
        <Banner tone="info" onDismiss={() => setNotice(null)}>
          {notice}
        </Banner>
      ) : null}
      <Loaded resource={keys}>
        {(list) =>
          list.length === 0 ? (
            <p className="muted">You have no access keys.</p>
          ) : (
            <ul className="card key-list" aria-label="Access keys">
              {list.map((accessKey) => (
                <AccessKeyRow key={accessKey.id} accessKey={accessKey} onRevoke={setRevoking} />
              ))}
            </ul>
          )
        }
      </Loaded>
      {revoking ? (
        <ConfirmDialog
          title={`Revoke ${revoking.name}?`}
          consequence="Any program that uses this key is refused from its very next call. This cannot be undone: it needs a new key to work again. Nothing it already added is removed."
          confirmLabel="Revoke key"
          danger
          onConfirm={() => revoke(revoking)}
          onClose={() => setRevoking(null)}
        />
      ) : null}
    </SettingsLayout>
  );
}
