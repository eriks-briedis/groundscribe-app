import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { CheckStatus, ConnectionSave, ModelConnection } from '@/api/connections';
import { WRITER, backendFor, openApp } from '@/test/app';
import { noContent, refusal } from '@/test/backend';
import { API_TYPES, connection, fieldRefusal, report, testAnswer } from '@/test/connections';

afterEach(() => vi.unstubAllGlobals());

interface Answers {
  save?: (body: ConnectionSave) => unknown;
  test?: (body: ConnectionSave) => unknown;
  remove?: () => unknown;
}

/** A backend holding `stored` (or nothing) that answers the model routes as the real one does, unless told otherwise. */
function backendWith(stored: ModelConnection | null, answers: Answers = {}) {
  return backendFor(WRITER, {
    '/settings/api-types': API_TYPES,
    '/settings/model-connection': (request: { method: string; body: unknown }) => {
      if (request.method === 'DELETE') return answers.remove?.() ?? noContent();
      if (request.method === 'PUT') {
        const body = request.body as ConnectionSave;
        return (
          answers.save?.(body) ??
          connection({
            name: body.name,
            api_type: body.api_type as ModelConnection['api_type'],
            base_url: body.base_url,
            model: body.model,
            has_api_key: body.api_key !== null || body.keep_api_key,
          })
        );
      }
      return { connection: stored };
    },
    '/settings/model-connection/test': (request: { body: unknown }) =>
      answers.test?.(request.body as ConnectionSave) ?? testAnswer(),
  });
}

const name = () => screen.findByLabelText('Connection name');
const type = () => screen.getByLabelText('API type');
const url = () => screen.getByLabelText('Base URL');
const key = () => screen.getByLabelText(/^API key/);
const model = () => screen.getByLabelText('Model identifier');
const press = (label: string) => userEvent.click(screen.getByRole('button', { name: label }));

async function fillEndpoint(base = 'https://api.example.com/v1', modelId = 'example-model') {
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText('Base URL'), base);
  await user.type(model(), modelId);
  return user;
}

const STORED = connection({ has_api_key: true });

describe('the model connection screen', () => {
  it('opens with defaults and no result when no connection is stored', async () => {
    backendWith(null);
    openApp('/settings/model');

    expect(await screen.findByRole('heading', { name: 'Model connection', level: 1 })).toBeInTheDocument();
    expect(await name()).toHaveValue('My model');
    expect(type()).toHaveValue('openai_compatible');
    expect(url()).toHaveValue('');
    expect(key()).toHaveValue('');
    expect(model()).toHaveValue('');
    expect(screen.queryByRole('heading', { name: 'Test result' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Remove connection' })).not.toBeInTheDocument();
    expect(screen.queryByText('Skip for now')).not.toBeInTheDocument();
    expect(document.title).toContain('Model connection');
  });

  it('says what the connection is for and what it sends', async () => {
    backendWith(null);
    openApp('/settings/model');

    expect(await screen.findByText(/never shared with other people on this server/)).toBeInTheDocument();
    for (const heading of ['One connection, three uses', 'What gets sent', 'No silent fallback', 'Works without a model']) {
      expect(screen.getByRole('heading', { name: heading })).toBeInTheDocument();
    }
    expect(screen.queryByText(/being built/)).not.toBeInTheDocument();
    expect(screen.getByText('A draft sends your brief, and the text of the sources you chose.')).toBeInTheDocument();
    expect(screen.getByText('An edit sends the text you selected, the text around it, the source passages linked to it and your comment.')).toBeInTheDocument();
    expect(screen.getByText('A claim check sends the text of the article, to find its factual sentences, and each claim with the passages of your sources that may bear on it.')).toBeInTheDocument();
    expect(screen.getByText(/Nothing is sent while you write, save or export\./)).toBeInTheDocument();
  });

  it('fills the form from the stored connection and shows its stored report', async () => {
    backendWith(
      connection({
        has_api_key: true,
        tested_at: new Date(Date.now() - 3 * 3600_000).toISOString(),
        test_report: report({ model_calls: 3 }),
      }),
    );
    openApp('/settings/model');

    expect(await name()).toHaveValue('Local model');
    expect(url()).toHaveValue('https://api.example.com/v1');
    expect(model()).toHaveValue('example-model');
    expect(key()).toHaveValue('');
    expect(key()).toHaveAttribute('placeholder', 'A key is saved. Type to replace it.');
    expect(screen.getByText('This connection works.')).toBeInTheDocument();
    expect(screen.getByText(/small requests were sent/)).toHaveTextContent(
      '3 small requests were sent to this endpoint. Tested 3 hours ago.',
    );
    expect(screen.getByRole('button', { name: 'Remove connection' })).toBeInTheDocument();
    expect(screen.queryByText(/for the settings before your changes/i)).not.toBeInTheDocument();
  });

  it('changes the base URL placeholder and help with the API type', async () => {
    backendWith(null);
    const user = userEvent.setup();
    openApp('/settings/model');
    await name();

    expect(url()).toHaveAttribute('placeholder', 'https://api.example.com/v1');
    expect(url()).toHaveAccessibleDescription(/Include the version part, for example https:\/\/api\.example\.com\/v1\. GroundScribe adds \/chat\/completions\./);

    await user.selectOptions(type(), 'anthropic');
    expect(url()).toHaveAttribute('placeholder', 'https://api.example.com');
    expect(url()).toHaveAccessibleDescription(/The address without a path\. GroundScribe adds \/v1\/messages\./);

    await user.selectOptions(type(), 'ollama');
    expect(url()).toHaveAttribute('placeholder', 'http://localhost:11434');
    expect(url()).toHaveAccessibleDescription(/The address of the Ollama server, for example http:\/\/localhost:11434\./);
    expect(url()).toHaveAccessibleDescription(/plain API endpoint\. A router's own authentication and routing stay outside the app\./);
    expect(url()).toHaveValue('');
  });

  it('sends nothing to the test route until the button is pressed', async () => {
    const backend = backendWith(STORED);
    openApp('/settings/model');
    await name();
    await userEvent.type(model(), '-2');

    expect(backend.requests.some((request) => request.path.endsWith('/test'))).toBe(false);
  });

  describe('saving', () => {
    it('sends the fields with a new key, on Enter, and shows the stored state', async () => {
      const backend = backendWith(null);
      openApp('/settings/model');
      const user = await fillEndpoint();
      await user.type(key(), 'sk-test-1234{Enter}');

      expect(await screen.findByRole('status')).toHaveTextContent('Saved. This connection has not been tested yet.');
      expect(backend.commands[0]).toMatchObject({
        method: 'PUT',
        body: {
          name: 'My model',
          api_type: 'openai_compatible',
          base_url: 'https://api.example.com/v1',
          api_key: 'sk-test-1234',
          keep_api_key: false,
          model: 'example-model',
          test_id: null,
        },
      });
      expect(key()).toHaveValue('');
      expect(key()).toHaveAttribute('placeholder', 'A key is saved. Type to replace it.');
      expect(screen.getByRole('button', { name: 'Remove connection' })).toBeInTheDocument();
    });

    it('keeps the stored key when none is typed', async () => {
      const backend = backendWith(STORED);
      openApp('/settings/model');
      await name();

      await press('Save');

      await screen.findByText('Saved.');
      expect(backend.commands[0]?.body).toMatchObject({ api_key: null, keep_api_key: true });
    });

    it('removes the stored key only after the person asks, and can take the request back', async () => {
      const backend = backendWith(STORED);
      openApp('/settings/model');
      await name();

      await press('Remove the saved key');
      expect(screen.getByText('The key will be removed when you save.')).toBeInTheDocument();
      await press('Undo');
      expect(screen.queryByText('The key will be removed when you save.')).not.toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Remove the saved key' })).toBeInTheDocument();

      await press('Remove the saved key');
      await press('Save');

      await screen.findByText('Saved.');
      expect(backend.commands[0]?.body).toMatchObject({ api_key: null, keep_api_key: false });
      expect(key()).toHaveAttribute('placeholder', 'Leave empty if the endpoint needs none');
    });

    it('sends a typed key instead of a removal', async () => {
      const backend = backendWith(STORED);
      const user = userEvent.setup();
      openApp('/settings/model');
      await name();

      await press('Remove the saved key');
      await user.type(key(), 'sk-test-5678');
      await press('Save');

      await screen.findByText('Saved.');
      expect(backend.commands[0]?.body).toMatchObject({ api_key: 'sk-test-5678', keep_api_key: false });
    });

    it('sends no key and does not keep one when none was ever saved', async () => {
      const backend = backendWith(null);
      openApp('/settings/model');
      await fillEndpoint();

      await press('Save');

      await screen.findByText('Saved.');
      expect(backend.commands[0]?.body).toMatchObject({ api_key: null, keep_api_key: false });
    });

    it('is disabled while it is saving', async () => {
      let release: () => void = () => undefined;
      const held = new Promise<void>((resolve) => (release = resolve));
      backendWith(null, {
        save: async () => {
          await held;
          return connection();
        },
      });
      openApp('/settings/model');
      await fillEndpoint();

      await press('Save');

      expect(await screen.findByRole('button', { name: 'Saving…' })).toBeDisabled();
      release();
      expect(await screen.findByRole('button', { name: 'Save' })).toBeEnabled();
    });

    it('says the stored connection was tested when the test came with it', async () => {
      backendWith(null, {
        save: () => connection({ tested_at: new Date().toISOString(), test_report: report() }),
      });
      openApp('/settings/model');
      await fillEndpoint();

      await press('Save');

      expect(await screen.findByRole('status')).toHaveTextContent(/^Saved\.\s*Dismiss$/);
    });

    it.each([
      ['name', () => screen.getByLabelText('Connection name'), 'The name must be 1 to 80 characters long.'],
      ['api_type', () => type(), 'Unknown API type. Choose one of: ollama.'],
      ['base_url', () => url(), 'The base URL must start with http:// or https://.'],
      ['api_key', () => key(), 'The key contains characters it cannot have.'],
      ['model', () => model(), 'The model identifier must be 1 to 200 characters long.'],
    ])('shows a refusal of %s beside that field and keeps what was typed', async (field, control, sentence) => {
      backendWith(null, { save: () => fieldRefusal(field, sentence) });
      openApp('/settings/model');
      const user = await fillEndpoint();
      await user.type(key(), 'sk-test-1234');

      await press('Save');

      await waitFor(() => expect(control()).toHaveAccessibleDescription(new RegExp(sentence.slice(0, 20))));
      expect(control()).toHaveFocus();
      expect(url()).toHaveValue('https://api.example.com/v1');
      expect(key()).toHaveValue('sk-test-1234');
      expect(screen.getByRole('button', { name: 'Save' })).toBeEnabled();
    });

    it('shows a refusal that names no field above the buttons', async () => {
      backendWith(null, { save: () => refusal(409, 'There is no saved key to keep.') });
      openApp('/settings/model');
      await fillEndpoint();

      await press('Save');

      expect(await screen.findByRole('alert')).toHaveTextContent('There is no saved key to keep.');
    });
  });

  describe('testing', () => {
    it('shows a spinner while testing, then the report with its five rows', async () => {
      let release: () => void = () => undefined;
      const held = new Promise<void>((resolve) => (release = resolve));
      const backend = backendWith(null, {
        test: async () => {
          await held;
          return testAnswer({ report: report({ model_calls: 3 }) });
        },
      });
      openApp('/settings/model');
      const user = await fillEndpoint();
      await user.type(key(), 'sk-test-1234');

      await press('Test connection');

      expect(await screen.findByText(/Testing… this sends a few small requests to your endpoint. Usually a few seconds. An endpoint that does not answer can take a few minutes to give up\./)).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Testing…' })).toBeDisabled();
      release();

      expect(await screen.findByText('This connection works.')).toBeInTheDocument();
      expect(screen.getByText('3 small requests were sent to this endpoint.')).toBeInTheDocument();
      const rows = within(screen.getByRole('region', { name: 'Test result' })).getAllByRole('listitem');
      expect(rows.map((row) => row.querySelector('.check__title')?.firstChild?.textContent)).toEqual([
        'Endpoint reachable, key accepted',
        'Chat completion with this model',
        'Structured output',
        'Streaming responses',
        'Model list',
      ]);
      expect(screen.getByText('Detail of reachable.')).toBeInTheDocument();
      expect(screen.getByText('Needed for reachable.')).toBeInTheDocument();
      expect(screen.queryByText(/Testing…/)).not.toBeInTheDocument();
      expect(backend.commands.find((c) => c.path.endsWith('/test'))?.body).toEqual({
        name: 'My model',
        api_type: 'openai_compatible',
        base_url: 'https://api.example.com/v1',
        api_key: 'sk-test-1234',
        keep_api_key: false,
        model: 'example-model',
      });
    });

    it('says a single request in the singular', async () => {
      backendWith(null, { test: () => testAnswer({ report: report({ model_calls: 1 }) }) });
      openApp('/settings/model');
      await fillEndpoint();

      await press('Test connection');

      expect(await screen.findByText('1 small request was sent to this endpoint.')).toBeInTheDocument();
    });

    it.each<[CheckStatus, string, string]>([
      ['works', 'Works', 'check'],
      ['not_available', 'Not available', 'not-available'],
      ['failed', 'Failed', 'not-readable'],
      ['skipped', 'Not tested', 'unchecked'],
      ['inconclusive', 'No answer', 'unsupported'],
    ])('shows a %s check with the word %s and an icon', async (status, word, icon) => {
      backendWith(null, {
        test: () => testAnswer({ report: report({}, ['works', 'works', 'works', 'works', status]) }),
      });
      openApp('/settings/model');
      await fillEndpoint();

      await press('Test connection');

      const row = (await screen.findByText('Model list')).closest('li');
      expect(within(row as HTMLElement).getByText(word)).toBeInTheDocument();
      expect(row?.querySelector(`svg[data-icon="${icon}"]`)).not.toBeNull();
    });

    it('says the connection cannot be used yet when the report is not usable', async () => {
      backendWith(null, {
        test: () => testAnswer({ report: report({ usable: false }, ['failed', 'skipped', 'skipped', 'skipped', 'skipped']) }),
      });
      openApp('/settings/model');
      await fillEndpoint();

      await press('Test connection');

      expect(await screen.findByText('This connection cannot be used yet.')).toBeInTheDocument();
      expect(screen.queryByText('This connection works.')).not.toBeInTheDocument();
    });

    it('offers to test again when an endpoint did not answer, and tests again', async () => {
      const backend = backendWith(null, {
        test: () => testAnswer({ report: report({ usable: false }, ['works', 'works', 'inconclusive', 'works', 'works']) }),
      });
      openApp('/settings/model');
      await fillEndpoint();
      await press('Test connection');

      expect(await screen.findByText('The endpoint did not answer some requests in time.')).toBeInTheDocument();
      await press('Test again');

      await waitFor(() => expect(backend.commands.filter((c) => c.path.endsWith('/test'))).toHaveLength(2));
    });

    it('offers no second test when every request was answered', async () => {
      backendWith(null);
      openApp('/settings/model');
      await fillEndpoint();

      await press('Test connection');

      await screen.findByText('This connection works.');
      expect(screen.queryByRole('button', { name: 'Test again' })).not.toBeInTheDocument();
    });

    it('lists the adjustments the test made', async () => {
      backendWith(null, {
        test: () => testAnswer({ report: report({ notes: ['The output budget was sent as max_tokens.'] }) }),
      });
      openApp('/settings/model');
      await fillEndpoint();

      await press('Test connection');

      expect(await screen.findByRole('heading', { name: 'Adjustments' })).toBeInTheDocument();
      expect(screen.getByText('The output budget was sent as max_tokens.')).toBeInTheDocument();
    });

    it('offers the models the endpoint listed as suggestions and keeps free typing', async () => {
      backendWith(null, { test: () => testAnswer({ model_ids: ['example-model', 'other-model'] }) });
      openApp('/settings/model');
      await fillEndpoint();

      await press('Test connection');

      await waitFor(() => expect(model()).toHaveAccessibleDescription(/This endpoint lists 2 models\./));
      const options = [...document.querySelectorAll<HTMLOptionElement>('datalist option')];
      expect(options.map((option) => option.value)).toEqual(['example-model', 'other-model']);
      expect(model()).toHaveAttribute('list', document.querySelector('datalist')?.id);
      await userEvent.type(model(), '-mine');
      expect(model()).toHaveValue('example-model-mine');
    });

    it('offers no suggestions when the endpoint listed no models', async () => {
      backendWith(null);
      openApp('/settings/model');
      await fillEndpoint();

      await press('Test connection');

      await screen.findByText('This connection works.');
      expect(model()).not.toHaveAttribute('list');
      expect(model()).not.toHaveAccessibleDescription(/lists/);
    });

    it('marks the result as for earlier settings once a field changes, and back when it is restored', async () => {
      backendWith(null);
      openApp('/settings/model');
      const user = await fillEndpoint();
      await press('Test connection');
      await screen.findByText('This connection works.');
      expect(screen.queryByText(/Result for the settings before your changes/)).not.toBeInTheDocument();

      await user.type(model(), '2');

      expect(screen.getByText('Result for the settings before your changes. Test again to check the current ones.')).toBeInTheDocument();
      expect(screen.getByRole('region', { name: 'Test result' })).toHaveAttribute('data-stale');
      await user.type(model(), '{Backspace}');
      expect(screen.queryByText(/Result for the settings before your changes/)).not.toBeInTheDocument();
    });

    it('marks the stored result as for earlier settings when a field changes', async () => {
      backendWith(connection({ tested_at: new Date().toISOString(), test_report: report() }));
      openApp('/settings/model');
      await name();

      await userEvent.type(model(), '-other');

      expect(screen.getByText(/Result for the settings before your changes/)).toBeInTheDocument();
    });

    it('shows a refusal of the test beside its field', async () => {
      backendWith(null, {
        test: () => fieldRefusal('base_url', 'The base URL must not contain a query string.'),
      });
      openApp('/settings/model');
      await fillEndpoint();

      await press('Test connection');

      await waitFor(() => expect(url()).toHaveAccessibleDescription(/must not contain a query string/));
      expect(screen.getByRole('button', { name: 'Test connection' })).toBeEnabled();
    });

    it('says a test is already running', async () => {
      backendWith(null, { test: () => refusal(409, 'A test is already running.') });
      openApp('/settings/model');
      await fillEndpoint();

      await press('Test connection');

      expect(await screen.findByRole('alert')).toHaveTextContent('A test is already running.');
    });

    it('says when to try again after too many tests, counts down on the button and then enables it', async () => {
      backendWith(null, {
        test: () => refusal(429, 'Too many tests in a short time. Wait a moment and try again.', { 'Retry-After': '1' }),
      });
      openApp('/settings/model');
      await fillEndpoint();

      await press('Test connection');

      expect(await screen.findByRole('alert')).toHaveTextContent('Too many tests in a short time. Wait a moment and try again.');
      const waiting = screen.getByRole('button', { name: 'Test connection (1s)' });
      expect(waiting).toBeDisabled();
      await waitFor(() => expect(screen.getByRole('button', { name: 'Test connection' })).toBeEnabled(), { timeout: 3000 });
    });

    it('finishes quietly when the person left before the test did', async () => {
      let release: () => void = () => undefined;
      const held = new Promise<void>((resolve) => (release = resolve));
      const problems = vi.spyOn(console, 'error').mockImplementation(() => undefined);
      backendWith(null, {
        test: async () => {
          await held;
          return testAnswer();
        },
      });
      openApp('/settings/model');
      await fillEndpoint();
      await press('Test connection');
      await screen.findByText(/Testing… this sends/);

      await userEvent.click(screen.getByRole('link', { name: 'Password' }));
      await screen.findByRole('heading', { name: 'Password' });
      release();
      await new Promise((resolve) => setTimeout(resolve, 20));

      expect(problems).not.toHaveBeenCalled();
      problems.mockRestore();
    });
  });

  describe('test then save', () => {
    it('attaches the test to the save when nothing changed since', async () => {
      const backend = backendWith(null, { test: () => testAnswer({ test_id: 'test-42' }) });
      openApp('/settings/model');
      await fillEndpoint();
      await press('Test connection');
      await screen.findByText('This connection works.');

      await press('Save');

      await screen.findByText('Saved.');
      expect(backend.commands.find((c) => c.method === 'PUT')?.body).toMatchObject({ test_id: 'test-42' });
    });

    it('leaves the test off the save when a field changed since', async () => {
      const backend = backendWith(null, { test: () => testAnswer({ test_id: 'test-42' }) });
      const user = userEvent.setup();
      openApp('/settings/model');
      await fillEndpoint();
      await press('Test connection');
      await screen.findByText('This connection works.');

      await user.type(model(), '2');
      await press('Save');

      await screen.findByText('Saved.');
      expect(backend.commands.find((c) => c.method === 'PUT')?.body).toMatchObject({ test_id: null });
    });

    it('attaches the test again after a change is undone', async () => {
      const backend = backendWith(null, { test: () => testAnswer({ test_id: 'test-42' }) });
      const user = userEvent.setup();
      openApp('/settings/model');
      await fillEndpoint();
      await press('Test connection');
      await screen.findByText('This connection works.');

      await user.type(model(), '2{Backspace}');
      await press('Save');

      await screen.findByText('Saved.');
      expect(backend.commands.find((c) => c.method === 'PUT')?.body).toMatchObject({ test_id: 'test-42' });
    });

    it('shows the stored result after saving a tested connection', async () => {
      backendWith(null, {
        test: () => testAnswer({ report: report({ usable: false }, ['failed', 'skipped', 'skipped', 'skipped', 'skipped']) }),
        save: () => connection({ tested_at: new Date().toISOString(), test_report: report({ usable: false }) }),
      });
      openApp('/settings/model');
      await fillEndpoint();
      await press('Test connection');
      await screen.findByText('This connection cannot be used yet.');

      await press('Save');

      await screen.findByText('Saved.');
      expect(screen.getByText(/small requests were sent/)).toHaveTextContent(/Tested just now\./);
    });
  });

  describe('removing', () => {
    it('asks first, then returns to the empty form', async () => {
      const backend = backendWith(
        connection({ has_api_key: true, tested_at: new Date().toISOString(), test_report: report() }),
      );
      openApp('/settings/model');
      await name();

      await press('Remove connection');
      const dialog = screen.getByRole('dialog', { name: 'Remove this connection?' });
      expect(dialog).toHaveAccessibleDescription(
        'AI actions stop working until you add a connection again. Your articles and sources are not affected.',
      );
      expect(backend.commands).toHaveLength(0);
      await userEvent.click(within(dialog).getByRole('button', { name: 'Remove connection' }));

      await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
      expect(backend.commands[0]).toMatchObject({ method: 'DELETE', path: '/settings/model-connection' });
      expect(await name()).toHaveValue('My model');
      expect(url()).toHaveValue('');
      expect(model()).toHaveValue('');
      expect(key()).toHaveAttribute('placeholder', 'Leave empty if the endpoint needs none');
      expect(screen.queryByRole('heading', { name: 'Test result' })).not.toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'Remove connection' })).not.toBeInTheDocument();
    });

    it('keeps the connection when the person cancels', async () => {
      const backend = backendWith(STORED);
      openApp('/settings/model');
      await name();

      await press('Remove connection');
      await userEvent.click(screen.getByRole('button', { name: 'Cancel' }));

      expect(backend.commands).toHaveLength(0);
      expect(screen.getByRole('button', { name: 'Remove connection' })).toBeInTheDocument();
    });

    it('says why when the removal is refused and keeps the dialog open', async () => {
      backendWith(STORED, { remove: () => refusal(500, 'The connection could not be removed.') });
      openApp('/settings/model');
      await name();

      await press('Remove connection');
      await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Remove connection' }));

      expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent('The connection could not be removed.');
    });
  });

  describe('loading', () => {
    it('shows a spinner while loading', async () => {
      let release: () => void = () => undefined;
      const held = new Promise<void>((resolve) => (release = resolve));
      backendFor(WRITER, {
        '/settings/api-types': async () => {
          await held;
          return API_TYPES;
        },
        '/settings/model-connection': { connection: null },
      });
      openApp('/settings/model');

      await screen.findByRole('heading', { name: 'Model connection', level: 1 });
      expect(screen.getByText('Loading')).toBeInTheDocument();
      expect(screen.queryByLabelText('Base URL')).not.toBeInTheDocument();
      release();
      expect(await name()).toBeInTheDocument();
    });

    it('says why it could not load and loads again on request', async () => {
      let failing = true;
      backendFor(WRITER, {
        '/settings/api-types': API_TYPES,
        '/settings/model-connection': () => (failing ? refusal(500, 'The connection could not be read.') : { connection: null }),
      });
      openApp('/settings/model');

      expect(await screen.findByRole('alert')).toHaveTextContent('The connection could not be read.');
      failing = false;
      await press('Try again');

      expect(await name()).toHaveValue('My model');
    });
  });
});
