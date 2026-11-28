# Architecture

```
browser (React)  ──/api──▶  API (FastAPI)  ──▶  database + content store
      ▲  job events (SSE)        │ enqueue
      └────────────────────  worker  ──▶  the user's model endpoint
```

The parts share one database and one content store:

- the **API** serves the web app's requests,
- the **worker** runs background jobs (anything slow, including every model
  call),
- the **web app** is a static bundle.

**One process by default.** `groundscribe serve` migrates the database and then
runs all three in a single process: the API mounted under `/api`, the built web
app everywhere else, and the worker as a task on the server's event loop. This
is what the container runs.

The parts can also run apart. `groundscribe serve --no-worker` with one or more
`groundscribe worker run` processes moves the jobs out of the serving process.
In development `scripts/dev.sh` runs the API with reload, a worker, and Vite,
which serves the web app and proxies `/api` to the API with the prefix removed.
The API's own routes therefore have no `/api` prefix in either arrangement, and
one build of the web app works in both.

This page describes what exists today. It grows as features are added.

## Backend packages

All under `backend/src/groundscribe/`.

| Package | Responsibility |
|---|---|
| `db` | Engine and session set-up, transaction helpers, column types |
| `accounts` | Users, sessions, one-time links, sign-in throttling, the ownership rule |
| `storage` | Content-addressed blob store and immutable snapshots on top of it |
| `document` | Reading the article document: validation, plain text, annotations, diff |
| `projects` | Projects, their revisions, saving and restoring |
| `jobs` | Durable job queue, worker loop, job event stream |
| `llm` | Model client protocol, clients per API dialect, structured generation |
| `prompts` | Loader for versioned prompt templates |
| `provenance` | Record of each operation and every model call it made |
| `privacy` | Encryption at rest for stored content and secrets |
| `observability` | Structured, redacted logging |
| `api` | HTTP application, dependencies, contract export |
| `app` | Wiring: builds the runtime the API and worker share; runs migrations |
| `paths` | Where files are found: the data directory, and what ships with the code |
| `cli` | The `groundscribe` command |

## Database

SQLite by default, PostgreSQL through the `postgres` extra. The schema is
managed by Alembic migrations in `backend/alembic/`, applied by
`groundscribe serve` on every start and by `groundscribe db upgrade`; a test
asserts that
migrating an empty database yields exactly the mapped schema.

SQLite changes a constraint by rebuilding the table, which it refuses to do
while other rows reference it. Migrations therefore run on SQLite with
foreign-key enforcement off, and the whole database is checked for dangling
references before the migration commits.

On SQLite the engine uses write-ahead logging and takes the write lock at the
start of a writing transaction, so concurrent writers queue instead of failing
midway. **Transactions are kept short.** No transaction is ever held open
across a model call (see *Jobs*).

## Content store

Bytes (uploaded originals, document revisions, model requests and responses)
are stored once under their SHA-256 hash in the blob store. A *snapshot* row
points at a blob and records its type, size and parent. Snapshots are
write-once: a change is a new snapshot, which is what makes version history and
restore cheap.

Setting `GROUNDSCRIBE_ENCRYPT_BLOBS` encrypts blobs at rest. Small secrets,
such as a user's model API key, are always encrypted with a separate key
(`SecretBox`). Keys live in the key root or are supplied by environment
variable, and several keys can be listed to rotate them.

## The article document

An article is one JSON document: the editor's own tree, stored unchanged and
described in [document-format.md](document-format.md). The `document` package
reads it on the server. It is pure functions over that JSON, with no database
and no clock:

| Function | Gives |
|---|---|
| `validate` | The document, or `InvalidDocument` naming the place and the rule |
| `blocks` | The text blocks in order: id, type, plain text, nesting depth |
| `extract_annotations` | Claims and comments, as the editor's `extractAnnotations` lists them |
| `title_of`, `word_count`, `plain_text` | What a list of projects shows |
| `canonical_bytes`, `parse` | The one byte form a document is stored and hashed in |
| `diff.diff` | What changed between two documents, by block and by word |

Validation is strict: a node or mark type the schema does not have is refused,
never stored, because nothing downstream would know what to do with it. It
also refuses a document over 2 MB or nested more than 100 levels deep. The
message names the place (`doc.content[2]: unknown node type 'table'.`) and
never repeats the text.

Offsets in anchors and annotations count UTF-16 code units, as the editor
does. `document.utf16` converts between those and Python string indexes.

The fixtures in `backend/tests/fixtures/documents/` hold a document next to
the blocks, annotations, title and word count expected of it. They are written
by hand from the format description, and they are the contract a reader in
another language is held to.

## Projects and revisions

A project is one article and belongs to one user. Its document is kept as a
line of revisions numbered from 1. Each revision points at a snapshot holding
the document's canonical JSON, and records how it came about (`created`,
`autosave`, `saved`, `restored`, later `model_draft` and `model_edit`), an
optional name and its word count. The project row points at its current
revision, the *head*, and carries that document's hash as `document_etag`.

**Saving** (`projects.saving`) needs no model, no score and no approval.

1. The document is validated, serialised and hashed before the database is
   touched, so the transaction that follows is short.
2. If the hash equals the project's etag, the text is already stored: nothing
   is written.
3. Otherwise the save must name, as `base_etag`, the etag of the document it
   was edited from. If the project has moved on (another tab saved), the save
   is refused with 409 and the current etag and revision. The client offers to
   reload, or to keep its own text by sending it again with `force`. Nothing is
   overwritten silently.
4. An **autosave** replaces the head revision's document in place when the
   head is itself an unnamed autosave created less than ten minutes ago
   (`AUTOSAVE_WINDOW`) and the save continues from it (`base_etag` is
   current); otherwise it adds a revision. A forced save always adds one, so
   the text it writes over stays in the history. A writing session
   therefore leaves a recoverable revision at least every ten minutes, without
   one per pause in typing. The window runs from when the revision was created,
   so steady typing cannot keep one revision alive for hours.
5. A **checkpoint** (the person pressed save) always leaves a `saved` revision.
   A revision of any kind but `autosave`, or one with a name, is never updated
   in place.

A save takes the project's row lock first (on SQLite, the database's write
lock), so two saves to one project run one after the other and the second sees
what the first wrote.

**Restoring** a revision adds a new head of kind `restored` holding that
revision's document. History is only added to: the restored revision and
everything after it stay where they are, so a restore can itself be undone. It
takes a `base_etag` like a save, so work saved from another tab is not replaced
unseen.

**Titles.** A project's title is its own field. Until the person renames the
project it follows the document's title on every save: the first level-1
heading, else how the text begins.

**Deleting** a project deletes its revisions. Jobs and operations that named
the project stay, with the project cleared. Stored bytes are content-addressed
and may be shared, so they are left in place.

**Comparing** two revisions (`document.diff`) pairs blocks by id, then pairs
the rest by their text, and marks each block unchanged, changed, added, removed
or moved. A changed block is compared word by word. Above 200,000 characters
the comparison stops at whole blocks and says so (`granularity`).

## Jobs

Slow work runs in the worker, not in a request.

- **Queue.** A job has a `kind`, a JSON payload, an owner and a status. Jobs
  with the same `dedupe_key` collapse into one active job; `supersede` replaces
  a pending one with newer input.
- **Claiming.** A worker claims a job with a conditional update, so two workers
  never run the same job. A running job renews a heartbeat; a job whose
  heartbeat stops is reclaimed after its lease expires.
- **Handlers** are `async` functions registered by kind. A handler gets a
  `JobContext` with `transaction()` for short units of database work,
  `emit()` for progress events and `cancelled()`. It reads its inputs in one
  transaction, makes the model call with **no transaction open**, and writes
  the result in another. Editing therefore never waits on a model.
- **Events.** Progress is appended to `job_events` and streamed to the browser
  as server-sent events from `GET /jobs/{id}/events`, to the job's owner only.

## Models

`llm.protocol.LLMClient` is the one interface every model client implements:
`complete` and `stream` over a provider-neutral request and response. A client
is constructed from explicit arguments only (base URL, optional key, model);
nothing is read from the environment, and there is no default provider.

Clients by API dialect:

| Dialect | Client |
|---|---|
| OpenAI-compatible Chat Completions | `llm.adapters.openai.OpenAIClient` |
| Ollama native API | `llm.adapters.ollama.OllamaClient` |

`llm.generation.StructuredGenerator` turns a prompt template plus a Pydantic
schema into a validated object. It supports three structured-output modes,
because OpenAI-compatible endpoints differ in what they honour: a native JSON
schema, JSON mode, and *prompted* (the schema is written into the prompt and
the reply is parsed). An invalid reply goes through a short repair ladder:
retry with the validation errors, then a constrained repair prompt, then
failure. A refusal, a truncated reply or a rejected schema is never retried.

`llm.fake.FakeLLMClient` is a scripted client for tests; the test suite never
calls a real model.

## Provenance

Every piece of model-assisted work is an `operation` (who, which project, what
kind, outcome). Each attempt at a model call is a `model_invocation` linked to
it, with the template id and version, the model, token usage, and snapshots of
the exact request and response. Requests and responses pass through a redactor
first, so keys and bearer tokens are never stored.

## Accounts and access

`accounts` holds four tables and the rules around them. Details for operators
are in [accounts.md](accounts.md).

| Table | Holds |
|---|---|
| `users` | Sign-in name (lowercased, unique), name, argon2id password hash, role, when disabled |
| `sessions` | SHA-256 of the session token, when opened, last used, absolute end, when revoked |
| `setup_tokens` | SHA-256 of a one-time link token, its purpose, expiry, when used |
| `sign_in_attempts` | Name as typed, client address, outcome, time; what throttling counts |

No table holds a password or a token, only hashes.

**The access check.** Every request passes through one guard in `api.app`.
Paths on a short public list (`/health`, `/auth/status`, `/auth/sign-in`,
`/setup/admin`, `/setup/tokens/*`) go through; everything else, including paths
that do not exist, needs a live session or gets 401. The check
(`api.access.require_session`) looks the session up on every request, so a
session that was revoked, has expired or belongs to a disabled account stops
working at once. It leaves the identity on the request, and routes receive it
through the `CurrentUser` and `AdminUser` dependencies.

**Forgery protection.** The same guard refuses any request that is not a GET,
HEAD or OPTIONS unless it repeats the `groundscribe_csrf` cookie in an
`X-CSRF-Token` header and, when the browser sends `Origin`, that origin is the
application's own host. This applies to public paths too.

**Flows that hash a password own their transactions.** Hashing is slow on
purpose, so sign-in, first-run setup, link redemption and password change read
what they need, hash with no transaction open, and then write. Sign-in also has
to record a failed attempt even though the request is refused, which a
request-scoped transaction would roll back.

**The ownership rule.** Every table that holds a user's material has a
`user_id` foreign key to `users`. A request loads such a row only through
`accounts.ownership.load_owned`, which raises `NotFound` both when the row does
not exist and when it belongs to someone else. The API answers 404 in both
cases, never 403, so an identifier cannot be probed. Jobs and projects are
under the rule, and a project's revisions are reached only through their
project; later tables follow the same pattern. The administrator role is
not an exception: no admin route returns anything but account records.

Two tests keep this honest as routes are added. One walks every route and
fails if a route with a path parameter is neither in the cross-user harness
(`backend/tests/ownership_harness.py`) nor exempted there with a reason. The
other calls every operation in the API contract without a session and expects
401 from all but the public list.

## API

`api.app.create_app` builds the application. Routes get a database session
through `SessionDep`, which commits when the handler returns and rolls back if
it raises. Every path outside the public list passes through the access check,
so a route added later is protected by default.

A refusal is `{"detail": "<message>"}` with the status the reason earns. A body
that fails validation is 422 with a list of `{loc, msg, type}`; the offending
input is never echoed, because the input to these routes includes passwords.

The OpenAPI document is exported to `contracts/openapi.json` and kept under
version control; the web app's types are generated from it. [api.md](api.md)
is a short tour of the routes.

## Serving in one process

`api.site.create_site` wraps the API application without changing it.

- **`/api/...`** is the API application, mounted. Its guard compares paths with
  the mount prefix removed (`api.http.route_path`), so the public list and the
  access check behave as they do unmounted. Nothing under `/api` falls through
  to the web app: an unknown path there is a JSON 401 or 404.
- **`/health`** answers at the root as well as under `/api`, for healthchecks.
- **`/assets/...`** are the build's content-hashed files, served with
  `Cache-Control: immutable`. A missing one is 404.
- **Any other GET** is a file of the build if one has that name, otherwise
  `index.html`, so a client-side route survives a reload. The page is served to
  anyone and is revalidated on each load; it carries a Content-Security-Policy
  that allows only this origin, `X-Content-Type-Options: nosniff` and
  `Referrer-Policy: same-origin`. A signed-out visitor gets the page, the page
  asks the API who is signed in, and the web app sends them to sign-in.

The worker starts with the server and stops with it. On shutdown the job in
hand is given a few seconds to finish; one that needs longer is handed back to
the queue and runs again on the next start.

**Files that ship with the application.** The migrations (`backend/alembic`)
and prompt templates (`prompts`) are edited in the checkout and copied into the
package when it is built; in the image the web build is copied in beside them.
`paths` looks inside the package first and falls back to the checkout, so the
command works from any directory, installed or not.

**The data directory.** The database, the blob root and the key root default to
`groundscribe.db`, `blobs/` and `keys/` under one directory
(`GROUNDSCRIBE_DATA_DIR`): `var/` in a checkout, `/data` in the container. Each
can still be set on its own.

## Web app

`frontend/src/`:

| Folder | Contents |
|---|---|
| `api/` | The only place that talks to the network: one client, and typed functions per area |
| `app/` | Router, route table and guards, session, header, page layouts, theme |
| `screens/` | One folder per area (`auth/`, `settings/`, `admin/`), one file per screen |
| `ui/` | Form controls, dialog, banner, badges, tabs, table, icons |
| `components/` | Larger shared pieces |
| `styles/` | Design tokens (`tokens.css`), base styles, prose and highlight styles |

**API client.** `contracts/api-types.ts` is generated from
`contracts/openapi.json`, and `api/client.ts` builds one typed client on it.
The client adds the CSRF header to every command, turns a refusal into an
`ApiError` carrying the server's sentence, repeats a GET once when the server
answers 503 (a busy database), and tells the session about any 401.

**Session.** `app/session.tsx` asks `GET /auth/status` once, when the
application starts; the answer says whether first-run setup is still needed
and who is signed in, and it sets the CSRF cookie. After that the session
changes in three ways only: a screen reports a sign-in, the header signs out,
or the client reports a 401. A 401 from any request means the session ended on
the server (expired, revoked, or the account was disabled), so the person is
signed out in the browser too. The two exceptions are sign-in itself, where
401 means a wrong name or password, and sign-out.

**Guards.** Every route in `app/routes.tsx` is wrapped in a guard naming who
may see it, and `app/guards.tsx` holds the whole decision as one function of
the session and the address:

| Situation | Result |
|---|---|
| No accounts yet | Every address leads to `/setup` |
| Signed out, protected address | `/sign-in?next=<address>`; signing in returns there |
| Signed out by choice | `/sign-in`, with no return address |
| Signed in, at `/sign-in` or `/setup` | `/projects`, or the `next` address |
| Signed in, not an administrator, at `/admin/*` | The not-found screen |
| `/setup/<token>` | Open to anyone once an account exists |

`next` is accepted only when it is a path inside the application. The guards
are a convenience for the person, not the protection: the server checks every
request, and an administrator-only screen asks for nothing until the guard has
let it render.

Colours, type and spacing are CSS custom properties taken from the mock-ups in
`design/`, with a light and a dark set. Fonts are bundled, so the app makes no
third-party requests. Guard tests enforce that network access stays in `api/`
and colour literals stay in `tokens.css`.
