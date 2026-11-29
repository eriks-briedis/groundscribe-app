import { useState } from 'react';

import {
  getModelConnection,
  listApiTypes,
  type ApiTypeOption,
  type ModelConnection,
} from '@/api/connections';
import { SettingsLayout } from '@/app/layouts';
import { Loaded, useResource } from '@/app/resource';

import { ConnectionAside } from './ConnectionAside';
import { ConnectionForm } from './ConnectionForm';

import '../../shared/screen.css';
import './model.css';

interface ConnectionData {
  types: ApiTypeOption[];
  connection: ModelConnection | null;
}

const load = async (): Promise<ConnectionData> => {
  const [types, connection] = await Promise.all([listApiTypes(), getModelConnection()]);
  return { types, connection };
};

function Panel({ types, connection }: ConnectionData) {
  const [stored, setStored] = useState(connection);
  // A new key remounts the form, so a removed connection brings back the empty form.
  const [removals, setRemovals] = useState(0);
  return (
    <ConnectionForm
      key={removals}
      types={types}
      stored={stored}
      onStored={setStored}
      onRemoved={() => {
        setStored(null);
        setRemovals((count) => count + 1);
      }}
    />
  );
}

export function ModelConnectionScreen() {
  const resource = useResource(load, []);
  return (
    <SettingsLayout aside={<ConnectionAside />}>
      <header className="screen-head">
        <h1 className="page-title">Model connection</h1>
        <p className="screen-lead">
          Bring your own endpoint. This connection belongs to your account only and is never shared
          with other people on this server.
        </p>
      </header>
      <Loaded resource={resource}>{(data) => <Panel {...data} />}</Loaded>
    </SettingsLayout>
  );
}
