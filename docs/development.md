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
| API contract up to date | `uv run groundscribe contracts export && git diff --exit-code contracts/` |
| Types (web) | `npm --prefix frontend run typecheck` |
| Tests (web) | `npm --prefix frontend test` |
| Build (web) | `npm --prefix frontend run build` |

CI (`.github/workflows/ci.yml`) runs all of them on every push and pull
request.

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
- `captured`: every log record written during the test.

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
in `test_ownership.py`. A route with a path parameter that is in neither table
fails the suite.

## Database changes

1. Change the mapped classes.
2. Add a migration in `backend/alembic/versions/`.
3. `uv run pytest backend/tests/test_migrations.py` checks that migrating an
   empty database produces exactly the mapped schema.

## Web app

- Add a screen by registering a route in `frontend/src/app/routes.tsx`.
- Use the primitives in `frontend/src/ui/`; do not introduce colour literals
  or direct `fetch` calls (guard tests fail on both).
- `/_ui` (development only) shows every primitive and highlight style in one
  page.

## Seeing it in a browser from the command line

`e2e/` holds Playwright with headless Chromium.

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
