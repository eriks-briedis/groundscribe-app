# Architecture

```
browser (React)  ──/api──▶  API (FastAPI)  ──▶  database + content store
      ▲  job events (SSE)        │ enqueue
      └────────────────────  worker  ──▶  the user's model endpoint
```

Three processes share one database and one content store:

- the **API** serves the web app's requests,
- the **worker** runs background jobs (anything slow, including every model
  call),
- the **web app** is a static bundle; in development Vite serves it and
  proxies `/api` to the API.

This page describes what exists today. It grows as features are added.

## Backend packages

All under `backend/src/groundscribe/`.

| Package | Responsibility |
|---|---|
| `db` | Engine and session set-up, transaction helpers, column types |
| `accounts` | Users, sessions, one-time links, sign-in throttling, the ownership rule |
| `storage` | Content-addressed blob store and immutable snapshots on top of it |
| `jobs` | Durable job queue, worker loop, job event stream |
| `llm` | Model client protocol, clients per API dialect, structured generation |
| `prompts` | Loader for versioned prompt templates |
| `provenance` | Record of each operation and every model call it made |
| `privacy` | Encryption at rest for stored content and secrets |
| `observability` | Structured, redacted logging |
| `api` | HTTP application, dependencies, contract export |
| `app` | Wiring: builds the runtime the API and worker share |
| `cli` | The `groundscribe` command |

## Database

SQLite by default, PostgreSQL through the `postgres` extra. The schema is
managed by Alembic migrations in `backend/alembic/`; a test asserts that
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
cases, never 403, so an identifier cannot be probed. Jobs are the first table
under the rule; later tables follow the same pattern. The administrator role is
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
version control; the web app's types are generated from it.

## Web app

`frontend/src/`:

| Folder | Contents |
|---|---|
| `api/` | The only place that talks to the network |
| `app/` | Router, header, page layouts, theme |
| `ui/` | Form controls, dialog, banner, badges, tabs, table, icons |
| `components/` | Larger shared pieces |
| `styles/` | Design tokens (`tokens.css`), base styles, prose and highlight styles |

Colours, type and spacing are CSS custom properties taken from the mock-ups in
`design/`, with a light and a dark set. Fonts are bundled, so the app makes no
third-party requests. Guard tests enforce that network access stays in `api/`
and colour literals stay in `tokens.css`.
