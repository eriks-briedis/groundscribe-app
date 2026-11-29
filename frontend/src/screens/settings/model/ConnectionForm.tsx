import { useState } from 'react';

import {
  deleteModelConnection,
  saveModelConnection,
  type ApiTypeOption,
  type ModelConnection,
} from '@/api/connections';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';
import { Select } from '@/ui/Select';
import { Spinner } from '@/ui/Spinner';
import { TextField } from '@/ui/TextField';

import { ConfirmDialog } from '../../shared/ConfirmDialog';
import { FormRefusal } from '../../shared/FormRefusal';
import { useForm } from '../../shared/useForm';
import { ApiKeyField } from './ApiKeyField';
import {
  initialValues,
  sameSettings,
  settingsOf,
  shownResult,
  type FieldName,
} from './settings';
import { TestResult } from './TestResult';
import { useConnectionTest } from './useConnectionTest';

const BASE_URL_HELP: Record<string, string> = {
  openai_compatible:
    'Include the version part, for example https://api.example.com/v1. GroundScribe adds /chat/completions.',
  anthropic: 'The address without a path. GroundScribe adds /v1/messages.',
  ollama: 'The address of the Ollama server, for example http://localhost:11434.',
};

const MODEL_LIST_ID = 'model-suggestions';

function modelHint(count: number): string {
  const listed = count === 1 ? ' This endpoint lists 1 model.' : ` This endpoint lists ${count} models.`;
  return `Typed by hand, exactly as the endpoint names it.${count > 0 ? listed : ''}`;
}

export interface ConnectionFormProps {
  types: readonly ApiTypeOption[];
  /** The stored connection as of now; the form's first values come from it. */
  stored: ModelConnection | null;
  onStored: (connection: ModelConnection) => void;
  onRemoved: () => void;
}

export function ConnectionForm({ types, stored, onStored, onRemoved }: ConnectionFormProps) {
  const test = useConnectionTest();
  const [removeKey, setRemoveKey] = useState(false);
  const [saved, setSaved] = useState<ModelConnection | null>(null);
  const [confirmingRemoval, setConfirmingRemoval] = useState(false);

  const form = useForm<FieldName>({
    initial: initialValues(stored),
    validate: () => ({}),
    send: async (values) => {
      setSaved(null);
      const settings = settingsOf(values, stored, removeKey);
      const connection = await saveModelConnection({ ...settings, test_id: test.testIdFor(settings) });
      onStored(connection);
      test.forget();
      form.setValue('api_key', '');
      setRemoveKey(false);
      setSaved(connection);
    },
  });

  const current = settingsOf(form.values, stored, removeKey);
  const shown = shownResult(test.tested, stored);
  const issue = test.problemFor(current);
  const apiType = types.find((type) => type.id === form.values.api_type);
  const testBlocked = test.testing || test.waitSeconds > 0;
  const runTest = () => void test.run(current);

  /** A field's binding, with the refusal of a test shown where a refusal of a save would be. */
  const bind = (name: FieldName) => {
    const field = form.field(name);
    return { ...field, error: field.error ?? (issue?.field === name ? issue.detail : undefined) };
  };

  return (
    <>
      <form ref={form.ref} className="card form-card" onSubmit={form.onSubmit} noValidate>
        {saved ? (
          <Banner tone="info" title="Saved." onDismiss={() => setSaved(null)}>
            {saved.tested_at === null ? 'This connection has not been tested yet.' : null}
          </Banner>
        ) : null}
        <div className="model-form__row">
          <TextField label="Connection name" placeholder="My model" autoComplete="off" {...bind('name')} />
          <Select
            label="API type"
            name="api_type"
            options={types.map((type) => ({ value: type.id, label: type.label }))}
            value={form.values.api_type}
            error={bind('api_type').error}
            onChange={(event) => form.setValue('api_type', event.target.value)}
          />
        </div>
        <TextField
          label="Base URL"
          type="url"
          mono
          autoComplete="off"
          placeholder={apiType?.base_url_hint}
          required
          hint={
            <>
              {BASE_URL_HELP[form.values.api_type]}{' '}
              GroundScribe treats this as a plain API endpoint. A router&apos;s own authentication and
              routing stay outside the app.
            </>
          }
          {...bind('base_url')}
        />
        <div className="model-form__row">
          <ApiKeyField
            value={form.values.api_key}
            error={bind('api_key').error}
            onChange={form.field('api_key').onChange}
            keySaved={stored?.has_api_key ?? false}
            removing={removeKey}
            onRemove={() => setRemoveKey(true)}
            onUndoRemove={() => setRemoveKey(false)}
          />
          <TextField
            label="Model identifier"
            mono
            autoComplete="off"
            placeholder="example-model"
            required
            list={test.modelIds.length > 0 ? MODEL_LIST_ID : undefined}
            hint={modelHint(test.modelIds.length)}
            {...bind('model')}
          />
          <datalist id={MODEL_LIST_ID}>
            {test.modelIds.map((id) => (
              <option key={id} value={id} />
            ))}
          </datalist>
        </div>
        <FormRefusal message={form.refusal} />
        {issue && issue.field === null ? <Banner tone="error">{issue.detail}</Banner> : null}
        <div className="model-form__actions">
          <Button variant="outline" size="lg" disabled={testBlocked} onClick={runTest}>
            {test.testing ? 'Testing…' : test.waitSeconds > 0 ? `Test connection (${test.waitSeconds}s)` : 'Test connection'}
          </Button>
          <Button type="submit" variant="primary" size="lg" disabled={form.sending}>
            {form.sending ? 'Saving…' : 'Save'}
          </Button>
          {stored ? (
            <Button variant="danger" size="lg" className="model-form__remove" onClick={() => setConfirmingRemoval(true)}>
              Remove connection
            </Button>
          ) : null}
        </div>
      </form>
      {test.testing ? (
        <Spinner
          label="Testing… this sends a few small requests to your endpoint. Usually a few seconds. An endpoint that does not answer can take a few minutes to give up."
          showLabel
        />
      ) : shown ? (
        <TestResult
          report={shown.report}
          testedAt={shown.testedAt}
          stale={!sameSettings(shown.settings, current)}
          testDisabled={testBlocked}
          onTestAgain={runTest}
        />
      ) : null}
      {confirmingRemoval ? (
        <ConfirmDialog
          danger
          title="Remove this connection?"
          consequence="AI actions stop working until you add a connection again. Your articles and sources are not affected."
          confirmLabel="Remove connection"
          onConfirm={async () => {
            await deleteModelConnection();
            onRemoved();
          }}
          onClose={() => setConfirmingRemoval(false)}
        />
      ) : null}
    </>
  );
}
