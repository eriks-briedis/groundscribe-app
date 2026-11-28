# HTTP API

A short tour. The exact reference, with every field, is the OpenAPI document in
[`contracts/openapi.json`](../contracts/openapi.json), which is generated from
the code (`uv run groundscribe contracts export`) and checked by CI.

`groundscribe serve` puts the API under `/api`; the paths below are relative to
that. The development server (`uvicorn groundscribe.api.asgi:served_app`)
serves them at the root, and Vite proxies `/api` to it.

## Signing in

There are no API keys. A client signs in with `POST /auth/sign-in` and the
server sets a session cookie (`groundscribe_session`, HttpOnly). Every route
needs that cookie except `/health`, `/auth/status`, `/auth/sign-in`,
`/setup/admin` and `/setup/tokens/{token}`; without it the answer is 401, also
for paths that do not exist. See [accounts.md](accounts.md) for sessions,
setup links and throttling.

Every request that is not a GET, HEAD or OPTIONS must repeat the
`groundscribe_csrf` cookie in an `X-CSRF-Token` header, and if it carries an
`Origin` header, that origin must be the application's own: scheme, host and
port. `GET /auth/status` sets the cookie if it is missing, so a client starts
there.

Every response carries `Cache-Control: no-store` and
`X-Content-Type-Options: nosniff`. A request body may be at most 3 MB. The
application serves no interactive documentation pages: the contract is the
file named above.

## Errors

| Status | Body | When |
|---|---|---|
| 400, 401, 403, 404, 409 | `{"detail": "<message>", "field"?: "<name>"}` | The message is written for the person at the screen. `field` is present when the refusal is about one input, and names it as the request does (`login`, `password`, `new_password`, `current_password`, `display_name`, `title`, `name`) |
| 409 | `{"detail"}` | Also: two requests made the same thing at the same moment, and this one lost. Nothing was changed |
| 404 | `{"detail": "No such project."}` | The row does not exist **or belongs to someone else**; the two are not told apart |
| 409 from a save or restore | `{"detail", "current_etag", "current_revision"}` | The document changed since `base_etag` |
| 422 | `{"detail": [{"loc", "msg", "type"}]}` | The request body or a parameter is malformed; the input is not echoed |
| 422 | `{"detail": "<message>", "field"?: "<name>"}` | A rule was broken: a password too short, a title too long, a document that does not validate |
| 413 | `{"detail"}` | The request body is over 3 MB |
| 429 | `{"detail", "field"?}` and `Retry-After` | Password checks for the account are paused after failed attempts: at sign-in, and at `POST /auth/password` (`field` is `current_password`) |
| 503 | `{"detail"}` and `Retry-After` | The database is busy; nothing was changed |

## Routes

### System

| Route | Does |
|---|---|
| `GET /health` | Says the application is up, and its version |

### Accounts (`auth`, `setup`)

| Route | Does |
|---|---|
| `GET /auth/status` | Who is signed in, whether first-run setup is still needed, and the installation's lifetimes (`session_idle_days`, `setup_link_hours`) |
| `POST /auth/sign-in` | Starts a session |
| `POST /auth/sign-out` | Ends the current session |
| `POST /auth/password` | Changes the signed-in user's password; wrong current passwords are counted and paused like failed sign-ins |
| `GET /auth/sessions` | Lists the user's own sessions, each with when it was last used and when it ends at the latest (`expires_at`) |
| `DELETE /auth/sessions/{session_id}` | Ends one of them |
| `POST /auth/sessions/revoke-others` | Ends all but the current one |
| `POST /setup/admin` | Creates the first administrator; works once |
| `GET /setup/tokens/{token}` | Says whose password a one-time link sets |
| `POST /setup/tokens/{token}` | Sets that password and signs in |

### Administration (`admin`, administrators only)

| Route | Does |
|---|---|
| `GET /admin/users` | Lists accounts |
| `POST /admin/users` | Creates an account and returns its setup link token, once, with its `purpose` (`setup`) |
| `POST /admin/users/{user_id}/disable` | Stops the account signing in, and ends its sessions and unused links |
| `POST /admin/users/{user_id}/enable` | Lets it sign in again |
| `POST /admin/users/{user_id}/reset` | Issues a password-reset link token (`purpose` is `reset`, or `setup` if no password was ever set); 409 for the administrator's own account |

No admin route returns anything a user has written.

### Jobs

| Route | Does |
|---|---|
| `GET /jobs/{job_id}` | The state of one of the user's background jobs |
| `GET /jobs/{job_id}/events` | Its progress as server-sent events; resumes after `Last-Event-ID`; ends when the job does or the session stops being valid |

### Projects

| Route | Does |
|---|---|
| `GET /projects` | The user's projects, most recently edited first |
| `POST /projects` | Creates one from `{title?, document?}`; with no document, an empty page |
| `PATCH /projects/{project_id}` | Renames it; the title then stops following the document |
| `DELETE /projects/{project_id}` | Deletes it and its revisions |

### Document

| Route | Does |
|---|---|
| `GET /projects/{project_id}/document` | The current document, its `etag` and head revision |
| `PUT /projects/{project_id}/document` | Saves `{document, base_etag, checkpoint?, force?}` |

A save names the `etag` it was edited from. The answer is `{etag, revision,
saved_at}`; keep the new `etag` for the next save. On 409, show the person the
choice: reload, or keep their text by sending the same save with `force: true`.
Without `checkpoint` the save is an autosave and may update the latest revision
in place; with it, the save always leaves a revision of its own. The rules are
in [architecture.md](architecture.md#projects-and-revisions).

### Revisions

Revisions are addressed by `ordinal`, counted from 1 within the project.

| Route | Does |
|---|---|
| `GET /projects/{project_id}/revisions` | Lists them, newest first, without documents |
| `GET /projects/{project_id}/revisions/{ordinal}` | One revision with its document |
| `PATCH /projects/{project_id}/revisions/{ordinal}` | Names it (`{"name": "..."}`, 1 to 80 characters) or clears the name (`null`) |
| `POST /projects/{project_id}/revisions/{ordinal}/restore` | Makes its document current again as a new revision; takes `{base_etag, force?}` like a save |
| `GET /projects/{project_id}/revisions/{ordinal}/diff?against=` | What changed from this revision to `against` (an ordinal, or `head`, the default) |

In a diff, each block has a `change` (`unchanged`, `changed`, `added`,
`removed`, `moved`) and `segments` of `{op, text}`. A `delete` segment is text
only in `{ordinal}`; an `insert` segment is text only in `against`. A `moved`
block may also have been edited: its segments say so.
