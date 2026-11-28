# Development

## Set-up

```sh
uv sync                       # backend environment
npm --prefix frontend install # web app dependencies
scripts/dev.sh                # migrate, then run API, worker and web app
```

`scripts/dev.sh` stops everything on Ctrl-C. `API_PORT`, `WEB_PORT` and `HOST`
change where it listens.

To run the parts separately:

```sh
uv run groundscribe db upgrade
uv run uvicorn groundscribe.api.asgi:served_app --factory --reload
uv run groundscribe worker run
npm --prefix frontend run dev
```

## Checks

| Check | Command |
|---|---|
| Lint | `uv run ruff check .` |
| Format | `uv run ruff format --check .` |
| Types (backend) | `uv run mypy` |
| Tests (backend), with the 90% coverage gate | `uv run pytest` |
| No forbidden model access paths | `uv run python scripts/check_no_workarounds.py` |
| API contract up to date | `uv run groundscribe contracts export && git diff --exit-code contracts/openapi.json` |
| API types up to date | `npm --prefix frontend run contract && git diff --exit-code contracts/api-types.ts` |
| Types (web) | `npm --prefix frontend run typecheck` |
| Tests (web) | `npm --prefix frontend test` |
| Build (web) | `npm --prefix frontend run build` |
| End to end, in a browser | `npm --prefix e2e run test:e2e` |

| Installed package migrates and serves | `scripts/check_installed_wheel.sh` |
| Container builds and answers | `docker compose up -d --build`, then open <http://localhost:8000> |

CI (`.github/workflows/ci.yml`) runs all of them on every push and pull
request.

To run the application the way an installation does, in one process and from
the built web app, see [installation.md](installation.md):

```sh
npm --prefix frontend run build
uv run groundscribe serve
```

## Backend tests

Tests live in `backend/tests/`. Useful fixtures (`conftest.py`):

- `db_session`: a session on an in-memory database, rolled back after the test.
- `transaction`: a factory of short committed transactions on a database file,
  for code that must be seen by a second connection (jobs, the worker).
- `blob_store`, `snapshot_store`: stores rooted in the test's temporary
  directory.
- `runtime`, `app`: the application as it is served, on the test's database,
  with a `clock` the test moves (`clock.advance(minutes=15)`).
- `browser`, `admin`, `new_browser`: a signed-out browser, one signed in as the
  first administrator, and a factory for more. A `Browser`
  (`account_helpers.py`) keeps its own cookies and sends the CSRF header, and
  `enrol(admin, browser)` creates an account and signs that browser in to it.
- `writer`: a browser signed in as an ordinary user.
- `captured`: every log record written during the test.

`document_helpers.py` builds documents (`doc(heading(1, "Title"), paragraph(2,
"Text"))`) and loads the shared fixtures in `fixtures/documents/`;
`project_helpers.py` calls the project routes as a browser does
(`create_project`, `open_document`, `saved`).

Model calls are scripted with `FakeLLMClient` (`llm_helpers.py`): a test states
what the model answers for a given call and asserts on what was sent.

The suite runs on SQLite. Set `GROUNDSCRIBE_TEST_DATABASE_URL` to run the
engine fixtures against another database instead, for example
`postgresql+psycopg://groundscribe:change-me@localhost:5432/groundscribe_test`;
use a database kept for tests, because its rows are deleted.

### Routes that serve a user's data

A new table that belongs to a user gets a `user_id` foreign key, and its routes
load rows through `accounts.ownership.load_owned`. Add each route that takes an
identifier to `OWNED_ROUTES` in `backend/tests/ownership_harness.py` and each
listing route to `LISTING_ROUTES`, and give the harness a row of the new kind
in `test_ownership.py`. A route that takes a body gets one in `BODIES`: a
request its owner would have accepted, since a body that fails validation is
refused before the route looks for the row. A route with a path parameter that
is in neither table fails the suite.

## Database changes

1. Change the mapped classes. A new module of them is imported in
   `backend/alembic/env.py` and `backend/tests/conftest.py`.
2. Add a migration in `backend/alembic/versions/`.
3. `uv run pytest backend/tests/test_migrations.py` checks that migrating an
   empty database produces exactly the mapped schema.

## Web app

- Add a screen under `frontend/src/screens/` and register it in
  `frontend/src/app/routes.tsx`, wrapped in `guarded(...)` with who may open
  it: `user`, `admin`, `guest`, `first-run` or `anyone`.
- Use the primitives in `frontend/src/ui/`; do not introduce colour literals
  or direct `fetch` calls (guard tests fail on both).
- `/_ui` (development only) shows every primitive and highlight style in one
  page.

### Calling the API

The web app's types are generated from the contract:

```sh
uv run groundscribe contracts export   # backend routes -> contracts/openapi.json
npm --prefix frontend run contract     # openapi.json   -> contracts/api-types.ts
```

Both files are kept under version control; a test and CI fail when
`api-types.ts` is not what the contract generates.

Screens never build a request themselves. Each area has a small module of
typed functions in `frontend/src/api/` (`auth.ts`, `admin.ts`, `jobs.ts`), all
on the one client in `client.ts`. To call a new route, regenerate the types and
add a function beside its neighbours:

```ts
export async function listSessions(): Promise<Session[]> {
  return unwrap(await api.GET('/auth/sessions'));
}
```

A failure is thrown as an `ApiError` with the HTTP `status`, the server's
`detail` as a sentence, the `field` a validation error names, and `retryAfter`
seconds when the server sent `Retry-After`. The client itself sends the CSRF
header, reports a 401 to the session (which returns the person to sign-in),
and repeats a GET once when the server answers 503.

### Forms

`screens/shared/useForm.ts` holds what every form here does: check on submit,
show each problem beside its field, move focus to the first one, keep what was
typed, and disable the button while sending. A server refusal goes beside the
field it concerns (`place`) or, when it concerns none, above the button.

### Web tests

Screen tests render the whole application at an address against
`fakeBackend` (`frontend/src/test/`), which replaces `fetch` only, so the real
client, session and router run:

```ts
backendFor(WRITER, { '/auth/sessions': [/* ... */] });
openApp('/settings/sessions');
```

## End-to-end tests

`e2e/tests/` holds Playwright specs that drive the real application in
headless Chromium.

```sh
npm --prefix e2e install
npx --prefix e2e playwright install chromium
npm --prefix e2e run test:e2e
```

The Playwright configuration starts everything itself through
`e2e/start-stack.sh`: it migrates a new SQLite database in a temporary
directory and runs the API on port 8041 and the web app on port 5185, so a run
never touches your development data or servers. Both ports must be free.
The temporary directory is removed when the run ends.

After a failure, `npx --prefix e2e playwright show-report e2e/playwright-report`
opens the report, with a trace of each failed test. `e2e/start-stack.sh` can
also be run by hand to look at a fresh installation at
<http://127.0.0.1:5185>.

## Seeing it in a browser from the command line

`e2e/shot.mjs` takes a screenshot of any page with the same headless Chromium.

```sh
npm --prefix e2e install
npx --prefix e2e playwright install chromium

# Screenshot a page of the running app
node e2e/shot.mjs http://127.0.0.1:5173/projects e2e/out/projects.png
node e2e/shot.mjs http://127.0.0.1:5173/projects e2e/out/projects-dark.png --dark --full

# Run steps first: steps.mjs default-exports `async (page) => { ... }`
node e2e/shot.mjs http://127.0.0.1:5173/sign-in e2e/out/after.png --steps steps.mjs
```

The script prints console errors and failed requests, so a blank page explains
itself.

To compare with the mock-ups, serve `design/` and screenshot the matching
screen:

```sh
npm --prefix e2e run design   # http://127.0.0.1:4173
node e2e/shot.mjs http://127.0.0.1:4173/SignIn.dc.html e2e/out/design-sign-in.png
```

The mock-ups need their viewer runtime in `design/_runtime/`, which is not kept
in the repository.
