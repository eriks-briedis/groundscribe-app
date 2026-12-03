# Development

## Set-up

```sh
uv sync                       # backend environment
npm --prefix frontend install # web app dependencies
scripts/dev.sh                # migrate, then run API, worker and web app
```

`scripts/dev.sh` stops everything on Ctrl-C. `API_PORT`, `WEB_PORT` and `HOST`
change where it listens.

To open the development server from another device, listen on every interface
with `HOST=0.0.0.0`. The dev server answers to IP addresses as it is; to open it
by a host name as well, list the names: `ALLOWED_HOSTS=desk.local scripts/dev.sh`.

To run the parts separately:

```sh
uv run groundscribe db upgrade
uv run uvicorn groundscribe.api.asgi:served_app --factory --reload
uv run groundscribe worker run
npm --prefix frontend run dev
```

## Checks

CI (`.github/workflows/ci.yml`) runs seven jobs on every pull request and on
every push to `main`. Each is listed below with the command that does the same
locally, in the order of the workflow. All of them must pass before a change is
merged.

Each job has a time limit, and a job that runs over it fails: 30 minutes for
`backend` and `e2e`, 20 for `postgres` and `container`, 15 for `package` and
`frontend`, and 5 for `markers`.

The backend commands run from the repository root after `uv sync`. The web app
commands need `npm --prefix frontend ci` once.

**1. `backend`: lint, types, tests**

| Step | Command |
|---|---|
| Ruff lint | `uv run ruff check .` |
| Ruff format | `uv run ruff format --check .` |
| mypy (strict) | `uv run mypy` |
| Tests, with the 90% coverage gate | `uv run pytest` |
| API contract is up to date | `uv run groundscribe contracts export && git diff --exit-code contracts/openapi.json` |

**2. `postgres`: the same tests on PostgreSQL.** Needs a PostgreSQL database kept
for tests, see [Backend tests](#backend-tests):

```sh
GROUNDSCRIBE_TEST_DATABASE_URL='postgresql+psycopg://...' uv run pytest --no-cov
```

**3. `markers`: no forbidden model access paths.** Uses only the standard
library:

```sh
python3 scripts/check_no_workarounds.py
```

**4. `package`: the installed wheel migrates and serves** from another
directory. It builds the wheel, installs it into a new environment and runs it
there. It serves on port 8099 (`PORT=8123` changes it):

```sh
scripts/check_installed_wheel.sh
```

**5. `container`: the image builds, answers and serves the web app.** Use a
Compose project name of its own and a free port, so that it cannot touch the
data volume of a container you run for real:

```sh
GROUNDSCRIBE_PORT=8199 docker compose -p groundscribe-check -f compose.yaml -f compose.build.yaml up --detach --build
curl --fail http://127.0.0.1:8199/health
curl --fail http://127.0.0.1:8199/ | grep '<div id="root">'
curl --fail http://127.0.0.1:8199/api/auth/status      # {"setup_required":true,"user":null,...
docker compose -p groundscribe-check down --volumes    # deletes only this project's volume
```

CI runs the same with the default port 8000.

**6. `frontend`: types, tests, build**

| Step | Command |
|---|---|
| API types are up to date | `npm --prefix frontend run contract && git diff --exit-code contracts/api-types.ts` |
| TypeScript (strict) | `npm --prefix frontend run typecheck` |
| Tests | `npm --prefix frontend test` |
| Build | `npm --prefix frontend run build` |

**7. `e2e`: end to end, in a browser.** Needs the backend environment and both
sets of web dependencies, and ports 8041 and 5185 free:

```sh
npm --prefix frontend ci
npm --prefix e2e ci
npx --prefix e2e playwright install chromium
npm --prefix e2e run test:e2e
```

See [End-to-end tests](#end-to-end-tests).

`.pre-commit-config.yaml` runs most of the fast checks on each commit: ruff,
ruff format, mypy, the forbidden-marker scan, file hygiene, and the
conventional-commit check of the message. Install it with
`uv run pre-commit install` and
`uv run pre-commit install --hook-type commit-msg`. It pins the same ruff as
`uv.lock`: when the lockfile's ruff changes, change the hook's `rev` with it.

To run the application the way an installation does, in one process and from
the built web app, see [installation.md](installation.md):

```sh
npm --prefix frontend run build
uv run groundscribe serve
```

## Releases

A release is a tag. `.github/workflows/release.yml` runs when a tag of the form
`vX.Y.Z` is pushed, and:

1. checks that the tag agrees with `version` in `pyproject.toml` and in
   `frontend/package.json`, and that `CHANGELOG.md` has a section for it;
2. builds the container image for amd64 and arm64, starts each and waits for
   `/health`, and pushes them to the GitHub container registry of the
   repository;
3. joins the two under the tags `X.Y.Z` and `latest`, and creates the GitHub
   release with the section of the changelog as its notes.

`compose.yaml` runs that image. After the first release, check in the
repository's **Packages** that the image is public: a registry package can
start out private, and then `docker compose up -d` fails for everyone else.

To make one:

```sh
# Set the version in pyproject.toml and frontend/package.json, then:
uv lock
npm --prefix frontend install --package-lock-only
uv run groundscribe contracts export
scripts/release_notes.sh X.Y.Z      # prints the notes; fails if there are none
git commit --all --message "chore: release X.Y.Z"
git tag vX.Y.Z
git push origin main vX.Y.Z
```

Tag a commit only after CI has passed on it: the release workflow does not run
the tests again.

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
- `serving_browser`, `agent`, `agent2`: the application with its lifespan
  running (which is what runs the MCP server), and a program holding an access
  key of `writer` or of `writer2` that calls `/mcp` and `/mcp/uploads` as a
  protocol client does (`mcp_helpers.py`: `agent.call("preview_source_import",
  ...)` answers the typed result and says whether it was an error). A server can
  be run once, so a test that needs `/mcp` takes one of these, and every
  application a test builds has a server of its own.
- `captured`: every log record written during the test.

`document_helpers.py` builds documents (`doc(heading(1, "Title"), paragraph(2,
"Text"))`) and loads the shared fixtures in `fixtures/documents/`;
`project_helpers.py` calls the project and article routes as a browser does
(`create_project`, which answers the project with its first `article`, `create_article`,
`open_document`, `saved`; `article_path(project)` is the start of the routes of an article).
`claim_helpers.Article` is a test's article with its project: `project_id` for the
sources, `id` and `path` for what is the article's.

Responses a `Browser` returns are `httpx2.Response`s: Starlette's test client
uses `httpx2` where it is installed, and the MCP SDK brings it in.

Model calls are scripted with `FakeLLMClient`, which is part of the package
(`groundscribe.llm.fake`); `llm_helpers.py` in the tests builds the generator
and recorder around it. A test states what the model answers for a given call
and asserts on what was sent.

The suite runs on SQLite by default. Set `GROUNDSCRIBE_TEST_DATABASE_URL` to
run every engine fixture on PostgreSQL instead. Use a database kept for tests:
its tables are dropped and created again at the start of a run, and emptied
after each test. A throwaway one in Docker:

```sh
docker run --detach --name groundscribe-test-db --publish 127.0.0.1:55432:5432 \
  --env POSTGRES_USER=groundscribe --env POSTGRES_PASSWORD=test-only \
  --env POSTGRES_DB=groundscribe_test postgres:17-alpine
GROUNDSCRIBE_TEST_DATABASE_URL='postgresql+psycopg://groundscribe:test-only@127.0.0.1:55432/groundscribe_test' \
  uv run pytest --no-cov
docker rm --force --volumes groundscribe-test-db
```

A test of something only SQLite does asks for the `sqlite_only` fixture and is
skipped there. Tests of rules that must hold under concurrency
(`test_account_races.py`) run real threads against the database, and are the
reason to run the suite on PostgreSQL after touching anything in `accounts`.

### Routes that serve a user's data

A new table that belongs to a user gets a `user_id` foreign key, and its routes
load rows through `accounts.ownership.load_owned`. Rows that hang from a project (sources) or
from one of its articles (versions, claims, comments, reviews) are reached through it instead:
`owned_project` for the project, and `owned_article` (`api/project_access.py`) for an article,
which also refuses an article that is in another project, "No such article.". Add each route that takes an
identifier to `OWNED_ROUTES` in `backend/tests/ownership_harness.py` and each
listing route to `LISTING_ROUTES`, and give the harness a row of the new kind
in `test_ownership.py`. A route that takes a body gets one in `BODIES`: a
request its owner would have accepted, since a body that fails validation is
refused before the route looks for the row. A route with a path parameter that
is in neither table fails the suite.

Code that writes an article takes its row locks through `projects.locks.lock_article` (the
project's row, then the article's), whatever else it locks in a project after those; see
[architecture.md](architecture.md#projects-articles-and-revisions). The PostgreSQL tests in
`test_row_locks.py` hold the order.

## Database changes

1. Change the mapped classes. A new module of them is imported in
   `backend/alembic/env.py` and `backend/tests/conftest.py`.
2. Add a migration in `backend/alembic/versions/`.
3. `uv run pytest backend/tests/test_migrations.py` checks that migrating an
   empty database produces exactly the mapped schema. A migration that moves rows is
   also tested with a populated database, up, down and up again (see
   `test_migration_articles.py`); with `GROUNDSCRIBE_TEST_DATABASE_URL` naming a PostgreSQL
   database that test runs on it too, in a schema of its own that it removes.

A migration runs in one transaction on both databases: `alembic/env.py` tells Alembic to
trust SQLite's transactional DDL, and checks before it commits that no row points at nothing,
so a migration that fails (or finds such a row) leaves the database as it was. Test a refusal
by checking that the version and every row are unchanged afterwards.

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
`detail` as a sentence, the `field` the refusal names (the server sends one
when a refusal is about a single input), and `retryAfter` seconds when the
server sent `Retry-After`. The client itself sends the CSRF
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
`e2e/start-stack.sh` (any bash from 3.2 on): it migrates a new SQLite database in a temporary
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

## README screenshots

The images in `docs/images/` (shown in the README) are taken from the running application, never
mocked up. `e2e/readme-screenshots/run.sh` retakes all of them:

```sh
e2e/readme-screenshots/run.sh              # writes docs/images/*.png
e2e/readme-screenshots/run.sh /tmp/shots   # or into another directory
```

It needs the set-up of the e2e suite (`npm --prefix e2e install`, `npx --prefix e2e playwright install
chromium`, and the frontend dependencies). Like `start-stack.sh` it runs a fresh database in a temporary
directory with the API, the worker and the web app, here on ports 8043 and 5187, so it can run beside
the e2e suite; it also starts a fake model endpoint on port 8079, and removes all of it when it ends.

- `shoot.mjs` signs in as the administrator, creates a `Writer` account, saves the fake endpoint
  (`http://127.0.0.1:8079/v1`, key `sk-test-1234`, model `example-model`) as Writer's connection, and
  builds the demo project through the web app: sources, a draft from a brief, a claim check, a review,
  comments with proposed edits, a table from `results.csv`, and two more articles. Every screenshot is
  1440 pixels wide at a scale of 1.5, in the light theme; a short page is cut where its content ends.
- `demo.mjs` holds the demo material: the project, three articles, three sources and the briefs. It is all
  invented. Keep it that way: no real names, addresses or data in an image.
- `fake-model.mjs` is the model: scripted drafts, claim verdicts, edits and a review for that material, in
  the manner of `e2e/tests/fakeModelEndpoint.ts`. Change a text in `demo.mjs` that the fake model quotes
  and change its quote there too.

The script exits with an error if the browser logs a console error or the API answers with a failure. Look
at every image before keeping it. Images are compressed without loss when Pillow is installed.
