# HTTP API

A short tour. The exact reference, with every field, is the OpenAPI document in
[`contracts/openapi.json`](../contracts/openapi.json), which is generated from
the code (`uv run groundscribe contracts export`) and checked by CI.

`groundscribe serve` puts the API under `/api`; the paths below are relative to
that. The development server (`uvicorn groundscribe.api.asgi:served_app`)
serves them at the root, and Vite proxies `/api` to it.

## Signing in

A client signs in with `POST /auth/sign-in` and the server sets a session
cookie (`groundscribe_session`, HttpOnly). Every route needs that cookie except
`/health`, `/auth/status`, `/auth/sign-in`, `/setup/admin` and
`/setup/tokens/{token}`; without it the answer is 401, also for paths that do not
exist. See [accounts.md](accounts.md) for sessions, setup links and throttling.

There is one other way in, and it opens one place: an **access key** (`gsk_…`),
sent as `Authorization: Bearer`, opens `/mcp` for a program such as a coding
assistant, and **no other route**. A session cookie does not open `/mcp`. Those
paths are described [below](#mcp-mcp-and-mcpuploads) and in
[mcp.md](mcp.md); the CSRF check does not apply to them, because nothing in
them is read from a cookie.

Every request that is not a GET, HEAD or OPTIONS must repeat the
`groundscribe_csrf` cookie in an `X-CSRF-Token` header, and if it carries an
`Origin` header, that origin must be the application's own: scheme, host and
port. `GET /auth/status` sets the cookie if it is missing, so a client starts
there.

Every response carries `Cache-Control: no-store` and
`X-Content-Type-Options: nosniff`. A request body may be at most 3 MB, except
where a route says otherwise (adding a file or pasted text, under
[Sources](#sources), and the two [`/mcp`](#mcp-mcp-and-mcpuploads) routes). The application serves no interactive documentation
pages: the contract is the file named above.

## Errors

| Status | Body | When |
|---|---|---|
| 400, 401, 403, 404, 409 | `{"detail": "<message>", "field"?: "<name>"}` | The message is written for the person at the screen. `field` is present when the refusal is about one input, and names it as the request does (`login`, `password`, `new_password`, `current_password`, `display_name`, `title` (of a project or an article), `name`, and for a model connection `api_type`, `base_url`, `api_key`, `model`; for a draft `pointers`, `source_ids`; for a note on the whole article `quote`; for a revision `comment_ids`; for a review `brief`, and for the decision about one of its notes `comment_id`; for a page of traces `before`, `job_id` and `article_id`) |
| 409 | `{"detail": "Add a model connection in Settings first.", "field": "connection"}` | A check, a draft, a request for edits, a revision or a review needs the saved model connection and there is none. `field` is `connection` on every route that says this, so a client tells it from the other 409s (a run already going, a comment already accepted) by the field and not by the words |
| 409 | `{"detail"}` | Also: two requests made the same thing at the same moment, and this one lost. Nothing was changed |
| 404 | `{"detail": "No such project."}` | The row does not exist **or belongs to someone else**; the two are not told apart |
| 404 | `{"detail": "No such article."}` | The article does not exist, or is not in the project named in the path (whoever's it is: an article of another of the user's projects is not found under this one either) |
| 409 from a save or restore | `{"detail", "current_etag", "current_revision"}` | The document changed since `base_etag` |
| 422 | `{"detail": [{"loc", "msg", "type"}]}` | The request body or a parameter is malformed; the input is not echoed |
| 422 | `{"detail": "<message>", "field"?: "<name>"}` | A rule was broken: a password too short, a title too long, a document that does not validate |
| 413 | `{"detail"}` | The request body is over 3 MB; or, on a route that adds a file, the file is over 25 MB |
| 429 | `{"detail", "field"?}` and `Retry-After` | Password checks for the account are paused after failed attempts: at sign-in, and at `POST /auth/password` (`field` is `current_password`). Also: more than six connection tests in a minute, more than five drafts, five revisions or five reviews, or six checks or runs of edits, for one article in a minute (the limits are the article's: another article of the project has its own) |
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
| `GET /jobs/{job_id}` | The state of one of the user's background jobs: `{id, kind, status, project_id, article_id, result, error_type, error_message, created_at, completed_at}`. `article_id` is the article the work is for (a check, a draft, edits, a revision, a review) and null for work that is the project's (reading a source) and after the article was deleted. A job is followed by its own id, whatever it is for |
| `GET /jobs/{job_id}/events` | Its progress as server-sent events; resumes after `Last-Event-ID`; ends when the job does or the session stops being valid. A job of a check, a draft, edits, a revision or a review that failed has an `error_message` in its `job.status` frames and its `job.failed` event that is a sentence for the writer, as the listings give: what it said when it stopped for a reason it knows, else "The check/draft/edits/revision/review stopped because of an unexpected error. Try again." The raw error is never sent |

### Projects

A project holds the sources its articles share, and the articles. It belongs to one user, and
another user's is "No such project." (404).

| Route | Does |
|---|---|
| `GET /projects` | The user's projects, the one with the article saved last first |
| `POST /projects` | Creates one with its first article from `{title?, document?}`: `title` names the project as the person's own name, which then never follows anything (without one, the project is named for its first article, as below), `document` is the article's first version (without one, an empty page). Answers 201 with the project and, as `article`, its first article, so that the editor can be opened in one step |
| `GET /projects/{project_id}` | The project |
| `PATCH /projects/{project_id}` | Renames it: `{title}`. The name is then the person's own and never follows an article again. Its articles keep their titles. It is not a change of the project: `updated_at` does not move |
| `DELETE /projects/{project_id}` | Deletes it with its articles (their versions, claims, comments and reviews), its sources and what was staged for it. 204 |

A project is `{id, title, created_at, updated_at, article_count, source_count}`. `title` is the
project's name. A project made with a `title`, or renamed, has the name the person chose and
keeps it. One made without keeps the title of its oldest article: its name changes when that
article's title does (a save that changes the first heading, a rename of the article), and when
the oldest article is deleted it becomes the title of the one that is then the oldest; while
the project has no article it keeps the name it has. `updated_at` is when the current document
of one of its articles last changed (a save, a restore, a draft or revision taken, a new or
copied article), which is what orders the list; renaming the project or an article, adding or
changing a source, and deleting an article do not move it.
`article_count` is how many articles it holds, and may be 0; `source_count` how many sources,
whatever their role or state. What `POST /projects` answers is that and `article`, an
[article](#articles) as below.

### Articles

An article is one document of a project, with its own versions, claims, comments, edits, reviews and
drafts, and the project's sources to draw on: every article sees all of them, and none is expected to use
all of them. It is owned through the project: a project that is not the user's is "No such project."
(404), and an article that is not in the project is "No such article." (404), whoever's it is.
The routes of an article in the other sections are all under `/projects/{project_id}/articles/{article_id}`.

| Route | Does |
|---|---|
| `GET /projects/{project_id}/articles` | `{articles: [...]}`: the project's articles, the one whose document was saved last first, each with what a list shows. It takes a fixed number of queries however many articles there are |
| `POST /projects/{project_id}/articles` | Makes an article from `{title?, document?}`: `title` is its own title (without one, it follows the document's first heading), `document` its first version (without one, an empty page). Answers 201 with the article |
| `PATCH /projects/{project_id}/articles/{article_id}` | Renames it: `{title}`; the title then stops following the document. Answers the article. Renaming is not an edit: `updated_at` does not move |
| `DELETE /projects/{project_id}/articles/{article_id}` | Deletes it with its versions, claims, comments, edits and reviews. The sources stay. Whatever it has waiting or running in the queue is cancelled first, and the traces of its model calls stay (`article_id` cleared). 204. The project may be left with no article |
| `POST /projects/{project_id}/articles/{article_id}/duplicate` | Makes a new article whose first version is the current text of this one, titled with the original's title and ` (copy)` (and so no longer following its document). Its comments, claims, reviews and versions are not copied, so the claim and comment marks are taken off its text; a table keeps the source it was copied from. Answers 201 with the new article |

An article is `{id, project_id, title, title_is_custom, created_at, updated_at, revision_ordinal, word_count,
findings}`. `title` follows the document's first heading on every save until the article is renamed
(`title_is_custom`: the person named it), so a save or a restore answers with the article and the client shows
the title the server derived. `updated_at` is when its document was last saved, `revision_ordinal` and
`word_count` are those of its current version. `findings` is `{contradicted, unsupported, needs_rechecking}`: how many of
the claims marked in the current document are in each of those states.

An entry of the list is an article and also `open_comment_count` and `claim_summary`.
`open_comment_count` counts the comments whose mark is in the document, and the notes on the whole
article, that no accepted edit or revision has answered yet. `claim_summary` has the six states as keys
(`unchecked`, `evidence_linked`, `needs_rechecking`, `unsupported`, `contradicted`, `resolved`),
all always present, and counts the claims marked in the current document, as
[the claims list](#claims) does.

### Sources

A source is a file or pasted text in a project, shared by all its articles, owned through the project: a
project that is not the user's is "No such project." (404), and a source that
is not in the project is "No such source." (404). Revisions are addressed by
`ordinal`, counted from 1 within the source. How sources are read and what
they hold is in [sources.md](sources.md).

| Route | Does |
|---|---|
| `GET /projects/{project_id}/sources` | The project's sources, in the order they were added, each with its current revision. The web app polls it while sources are being read, so it does not say which articles rest on them |
| `POST /projects/{project_id}/sources` | Adds a file: `multipart/form-data` with the part `file` and optionally the field `role` (`source`, the default, or `draft`). Answers 201 at once; the text is read in the background |
| `POST /projects/{project_id}/sources/text` | Adds pasted text from `{name, text, role?}`, kept as a Markdown file called `name` |
| `GET /projects/{project_id}/sources/search?q=&limit=` | The passages that best match `q` (1 to 200 characters; `limit` 10 by default, at most 50): `[{source: {id, name}, revision_ordinal, segment, score}]`, best first |
| `GET /projects/{project_id}/sources/{source_id}` | The source, all its revisions, newest first, and the articles that rest on it (`used_by`) |
| `PATCH /projects/{project_id}/sources/{source_id}` | Renames it or changes its `role`: `{name?, role?}` |
| `DELETE /projects/{project_id}/sources/{source_id}` | Deletes it with its revisions and segments. It is never refused because articles rest on it: the claims linked to it, in every article of the project, are marked as needing a check (their link says the source is no longer available), and a table copied from it says its source is gone. Name the articles first from `used_by` of the source's detail |
| `POST /projects/{project_id}/sources/{source_id}/revisions` | Replaces the file: `multipart/form-data` with `file` and optionally `name`. Adds a revision and makes it current; the earlier ones stay |
| `POST /projects/{project_id}/sources/{source_id}/retry` | Reads the current revision again; 409 unless it is `unreadable` or `failed`, or says `processing` though its job is gone or finished |
| `GET .../{source_id}/revisions/{ordinal}/segments?offset=&limit=&around=&before=` | `{total, segments}`, in ascending order; `limit` 200 by default, at most 1000; `around` (a segment's ordinal) centres the page on it; `before` (a segment's ordinal) gives the `limit` segments just before it, for reading backwards: take the first ordinal of the page as the next `before`, and an empty page is the start. `before` with `around` or a non-zero `offset` is 422 (`field: "before"`) |
| `GET .../{source_id}/revisions/{ordinal}/changes` | `{previous_ordinal, added, removed_count}`: the segments of this revision that the one before has no match for, and how many of the older revision's have none here; 409 until the revision is read |
| `GET .../{source_id}/revisions/{ordinal}/text` | `{text, locator_kind, char_count}`: the whole extracted text, which the segments' offsets point into; 409 until the revision is read |
| `GET .../{source_id}/revisions/{ordinal}/original` | The stored file, byte for byte, as an attachment (`application/octet-stream`, never shown inline) |
| `GET .../{source_id}/tables` | `{tables: [{index, label, columns, row_count}]}`: the tables of the source's newest revision that was read, for building a table of the article ([tables.md](tables.md)); empty for a source with none, or with no revision that was read |
| `GET .../{source_id}/tables/{index}?offset=&limit=` | `{columns, rows: [{row, cells}], row_count, revision}`: a page of that table's rows, in order, `offset` 0 and `limit` 100 by default, at most 500; 404 "No such table." when the source has no table `index` |

A source is `{id, name, origin, media_type, role, created_at, updated_at,
revision}`; one read on its own (`GET .../{source_id}`) also has `revisions` and `used_by`. `used_by` is
`[{id, title}]`: the articles of the project that rest on the source, the one saved last first, and empty when
none does (a new source, or one no article uses, which is nothing to be told about). An article rests on a
source when a claim marked in its current document is linked to a passage of it (a link that went stale
included), or when one of its tables was copied from it ([tables.md](tables.md)). The tables are known only
from the saved documents, so telling it means reading the current document of every article of the project:
that is why it is only in the detail, which is read when it is asked for, and not in the list. Replacing a file marks the
claims that rest on its changed passages in every article of the project as needing a check. A source's `revision` is `{ordinal, status, status_detail,
locator_kind, segment_count, char_count, size_bytes, content_hash, created_at,
extracted_at, job_id, origin_revision, origin_author, origin_recorded_at}`.
`content_hash` is the SHA-256 of the file. `origin` (where the original lives)
and the three `origin_` fields (which version it is, who wrote it, when) are
what a program said when it imported the source (see
[mcp.md](mcp.md)), and are null for a file added in the web app.
`status` is `processing`, `ready`, `unreadable` or `failed`; `status_detail` is
a sentence for the person, or null. While the status is `processing`, `job_id`
names the job reading the file: follow it with `GET /jobs/{job_id}/events`
(`source.extracting`, then `source.extracted` with `{status}`), or list the
sources again. A segment is `{ordinal, kind, text, locator, char_start,
char_end}`.

A file over 25 MB is refused with 413 `{"detail": "Files up to 25 MB can be
added."}`, and nothing is stored. A project holds at most 200 sources (409).

A table of a source is `{index, label, columns, row_count}`: `index` counts from 0
among the tables of the revision (a CSV or TSV file has one, a Markdown source one
for each pipe table), `label` is the source's name for a file and the nearest heading
above it, else `Table N`, for a pipe table (two tables under one heading are `Results`
and `Results (2)`, the first free number, as column names are told apart), and `columns` are the names made
distinct (an empty name is `Column N`, a repeated one ends ` (2)`, ` (3)`). A row is
`{row, cells}`: `row` is its number in the source (the header is row 0, so the first row
of a page of data is 1) and `cells` has one value for each of `columns`, as text
([sources.md](sources.md#tables-in-sources)). `revision` is the ordinal of the
source revision the page was read from: the newest that was read.

### Tables of the article

The tables of the saved article that were built from a source, and where each stands
against it ([tables.md](tables.md)). Owned through the article, like the document: a
project that is not the user's is "No such project." (404), and an article that is not in it "No such article." (404).
Both routes read the
**saved** article and never change it.

| Route | Does |
|---|---|
| `GET /projects/{project_id}/articles/{article_id}/tables` | `{tables: [...]}`: one entry for each table that has an `origin`, in article order. A table without one is not listed |
| `GET /projects/{project_id}/articles/{article_id}/tables/{table_id}/fresh` | The values of the table's chosen rows and columns in the newest revision of its source that was read, for "Update from source". 404 "No such table." for an id that is not a table with an origin in the saved article, 404 "The source of this table has been removed." when the source is gone, and 409 "No revision of the source has been read." when none of its revisions was read |

An entry of the list is `{table_id, source_id, source_title, state, rows, columns,
changed_by_hand, stale, missing_rows, missing_columns}`:

- `state` is `current`, `out_of_date` or `source_removed`. It is `out_of_date` exactly when `stale`
  is not empty; `missing_rows` and `missing_columns` do not decide it, so a table whose
  rows or columns are gone from the source is `current` again once it has been updated
  from the newest revision, and still lists what is gone.
- `source_title` is the source's name, or null once it is removed.
- `rows` and `columns` are the table's `origin.rows` and `origin.columns`: the
  source's row numbers and column names that its data rows and its columns were
  copied from, in the table's order.
- `changed_by_hand` is `[{row_index, column_index}]`: the cells whose text is not the
  value they were copied as. `row_index` counts the data rows from 0 (the header row
  is not counted) and `column_index` the columns from 0.
- `stale` is `[{row_index, column_index, now}]`: the chosen cells whose value in the
  source's newest revision that was read is not the one they were copied as. `now` is the
  new value, or null when the cell's row or column is gone from the source.
- `missing_rows` is the row numbers and `missing_columns` the column names that the
  source's newest revision that was read does not have, whenever they went. They are
  information for the writer, not a state. Both are empty when the source is removed,
  and so are `changed_by_hand` and `stale`.

The answer of `fresh` is `{table_id, source_id, revision, columns, rows: [{row, cells}]}`:
`columns` are the table's `origin.columns`, each of `rows` is one of `origin.rows` in order
with one value for each of `columns`, or null where the row or the column is gone,
and `revision` is the ordinal to put in the table's `origin.sourceRevision` when its cells
are replaced.

### Claims

A claim is a factual sentence marked in the article, with a state, linked
source passages and a history ([claims.md](claims.md)). Claims are owned
through the article: a project that is not the user's is "No such project."
(404), an article that is not in it "No such article." (404), a claim that is not in the
article (a claim of another article of the project included) is "No such claim." (404), and a
link that is not the claim's is "No such evidence." (404). They are created by
saving a document that marks a sentence; there is no route to create one.

| Route | Does |
|---|---|
| `GET /projects/{project_id}/articles/{article_id}/claims` | `{counts, claims, pending, check}`: the claims marked in the current document, oldest first. `counts` has the six states as keys (`unchecked`, `evidence_linked`, `needs_rechecking`, `unsupported`, `contradicted`, `resolved`), always all present, and counts attached claims only. `?include=detached` also lists the claims whose mark has left the document, flagged `attached: false` and not counted. `pending` holds the claims a check found that were never marked in the document (each has a `pending_anchor`), oldest first: the web app marks each one and saves. `check` is `{running_job_id, last}`: the id of a check that is waiting or running, or null, and `last`, the newest check that ended, `{finished_at, revision_ordinal, checked, proposed, discarded, error}` (`error` is the sentence it stopped with, else null; `revision_ordinal` is null when it stopped or had no sources), or null |
| `POST /projects/{project_id}/articles/{article_id}/claims/check` | Asks for a check by the saved model: `{scope: "all" \| "open" \| "claims", claim_ids}`. `claim_ids` is 1 to 200 claim ids for `claims` and must be absent or null for the others (422 with `field: "claim_ids"`). Answers 202 `{job_id}`; follow it with `GET /jobs/{job_id}/events`. 409 "Add a model connection in Settings first." (`field: "connection"`) without a saved connection, and only then; 429 with `Retry-After` after six requests for one article in a minute. A check still waiting is replaced by the newer request (the older job ends `superseded`); a check already running is not interrupted and its job is what is answered, so no second job is made, also when two requests arrive at the same moment (the article's row lock makes the second wait and then see the first). With no source text a check of scope `all` still finds the assertions, as unchecked claims, and the job's result says `note: "no_sources"`; the other scopes call no model |
| `DELETE /projects/{project_id}/articles/{article_id}/claims/{claim_id}` | Discards a claim a check found that was never marked in the document (one in `pending`). Answers 204; 409 "This claim is part of the article. Remove its mark in the editor instead." for any other claim |
| `GET /projects/{project_id}/articles/{article_id}/claims/{claim_id}` | The claim with `events`, oldest first |
| `POST /projects/{project_id}/articles/{article_id}/claims/{claim_id}/evidence` | Links a passage as the writer's own citation: `{source_id, revision_ordinal, segment_ordinal, quote?, note?}`. Answers 201 with the claim, or 200 when that passage was already linked |
| `DELETE /projects/{project_id}/articles/{article_id}/claims/{claim_id}/evidence/{evidence_id}` | Removes a link; answers the claim |
| `POST /projects/{project_id}/articles/{article_id}/claims/{claim_id}/resolve` | Keeps the sentence as written: `{reason, note?}`; answers the claim |
| `POST /projects/{project_id}/articles/{article_id}/claims/{claim_id}/reopen` | Opens a resolved claim again; answers the claim |
| `GET /projects/{project_id}/articles/{article_id}/claims/{claim_id}/candidates?q=&limit=` | Where evidence may be: `{hits, unreadable}` |

A check's job is of kind `check_claims`, with the payload `{scope, claim_ids}`.
Its events are `claims.progress` `{done, total}` after each group of claims
judged, and `claims.checked` with the result, which is `{checked, proposed,
discarded, unjudged, rejected_detections, capped, revision_ordinal, note}`
(`note` is null), or `{checked: 0, proposed: 0, discarded: 0, note:
"no_sources"}` when no source has text to check against. A check that stops on
an error fails the job, and its `error_message` is a sentence for the writer
beginning "The check stopped: ". How a check works is in
[claims.md](claims.md#how-checking-works).

A claim is `{id, text, state, kind, origin, reason, attached, pending_anchor,
checked_at, checked_revision_ordinal, checked_by, resolution, evidence,
updated_at}`. `state` is one of the six above; `kind` is `factual`, `opinion`,
`interpretation`, `quotation`, `figurative` or `unknown`; `origin` is `author`,
`model_draft` or `model_check`; `reason` is a sentence for the writer or null.
`pending_anchor` is `{block_id, start, end, quote}` (UTF-16 offsets) for a claim
not marked in the document yet, else null. `resolution` is `{reason, note,
resolved_at}` while the claim is resolved, else null, and its `reason` is
`source_wrong`, `evidence_elsewhere`, `interpretation` or `other`.
`updated_at` is when the claim last changed in the writer's work: its sentence, its
links, its resolution. A check that records its finding does not move it, so a
claim whose `updated_at` is later than `checked_at` was changed after it was
checked.

A link is `{id, source: {id, name}, source_revision_ordinal, segment_ordinal,
locator, locator_kind, segment_text, quote, note, stance, attached_by, stale,
created_at}`. `segment_ordinal`, `locator` and `segment_text` are null for a
link to a whole file; `locator` is that of a source segment
([Sources](#sources)). `stance` is `supports`, `contradicts` or `cited` (linked
by the writer, not assessed); `attached_by` is `author` or `model`; `stale` says
the passage is no longer in the source's current revision as it was. An event is
`{sequence, kind, revision_ordinal, actor, summary, created_at}`, with `kind`
one of `created`, `edited`, `checked`, `evidence_attached`, `evidence_removed`,
`source_changed`, `resolved`, `reopened`, `detached`, `reattached` and `actor`
one of `author`, `model`, `system`.

Linking a passage: the source must be in the project and not a draft, and the
revision must be the source's current one (409 if it was replaced, 404 if it
does not exist). With a `segment_ordinal` the revision must have been read (409)
and the passage must exist (404); a `quote`, if given, must occur in it with
whitespace compared loosely (422, `field: "quote"`). With `segment_ordinal:
null` the whole file is linked, for one that cannot be read as text, and `note`
(1 to 500 characters) is required (422, `field: "note"`). A claim holds at most
10 links (409). A link the writer made keeps `attached_by: "author"`; when a check's
verdict rests on that passage its `stance` is `supports` or `contradicts` and its
`quote` is the words the check verified, and it goes back to `cited` with the
writer's own quote when a later check does not rest on it. Resolving needs a `note` of up to 1000 characters when the
reason is `other` (422, `field: "note"`), and is refused with 409 unless the
claim is unchecked, potentially unsupported, contradicted or needs rechecking.
Reopening is refused with 409 unless it is resolved.

`candidates` ranks the passages of the project's sources for `q` (1 to 200
characters), or for the claim's own words when there is none; `limit` is 8 by
default, at most 20. `hits` has the shape of the results of
[`GET .../sources/search`](#sources). `unreadable` is `[{source: {id, name},
revision_ordinal}]`: current revisions of sources that are evidence and have no
text to read, which can be linked whole by hand.

### Draft

The model writes a first draft of the article in Markdown, from the writer's
pointers and, when there are any, their sources ([drafting.md](drafting.md)).
The server never changes the article: the web app inserts the Markdown. Drafts
are owned through the article: a project that is not the user's is "No such
project." (404), and an article that is not in it "No such article." (404). The sources it
draws on are all those of the project.

| Route | Does |
|---|---|
| `POST /projects/{project_id}/articles/{article_id}/draft` | Asks for a draft by the saved model: `{pointers?, notes?, reader?, length?, voice?, source_ids?}`. `pointers` and `notes` are up to 8,000 characters, `reader` up to 500, `voice` up to 2,000; text is stripped and an empty entry counts as null. `length` is `short`, `medium` (the default) or `long`: the article is asked to have 400 to 600, 900 to 1,200 or 1,500 to 2,000 words, the larger number being a limit. `source_ids` is the sources to draw on: null is every source that has been read, `[]` is none. Answers 202 `{job_id}`; follow it with `GET /jobs/{job_id}/events`. 409 "Add a model connection in Settings first." (`field: "connection"`) without a saved connection; 422 with `field: "pointers"` when `pointers` and `notes` are both empty and no source with text would be sent, and with `field: "source_ids"` when an id is not a source of the project (a source that exists but has not been read is skipped, not an error); 429 with `Retry-After` after five requests for one article in a minute. A draft already waiting or running is not replaced and does not count towards the limit: its job is answered. Otherwise 409 "Something is still being written for this article. Wait for it or stop it." while a review is waiting or running |
| `GET /projects/{project_id}/articles/{article_id}/draft` | `{running_job_id, last}`: the id of a draft that is waiting or running, or null, and `last`, the newest draft that succeeded or failed (a cancelled one is skipped), `{job_id, finished_at, brief, error, markdown, words, sources_used, sources_cut}`, or null. `brief` has the shape of the request, as stored. `error` is the sentence it stopped with, else null; `markdown` is the article, null on failure; `words` is 0 on failure; `sources_used` is how many sources had text sent; `sources_cut` says that not all the text of the sources fitted |
| `DELETE /projects/{project_id}/articles/{article_id}/draft` | Cancels the draft that is waiting or running. Answers 204, also when there is none |

A draft's job is of kind `draft_article`, with the request as its payload. Its
events are `draft.delta` `{text}`, the next piece of the Markdown as the model
wrote it (pieces of at least 200 characters or after 0.4 seconds, in order;
together they are a preview of the article, before the tidying described in
[drafting.md](drafting.md#what-the-application-does-to-the-answer)), and
`draft.done` `{markdown, words, sources_used, sources_cut}` with the article to
use, which is also the job's result. A draft that stops on an error fails the
job, and its `error_message` is a sentence for the writer beginning "The draft
stopped: " (or "The draft stopped because of an unexpected error. Try again." for
anything unforeseen, the connection's key that cannot be read excepted, which says
so). A cancelled job ends `cancelled`, sends no further event and has no result.

### Comments

A comment is an instruction the writer leaves on selected text, and the model
answers it with a proposed edit ([comments.md](comments.md)). The server never
changes the article: the web app applies an edit the writer accepts. Comments are
owned through the article: a project that is not the user's is "No such project."
(404), an article that is not in it "No such article." (404), a comment that is not in the
article is "No such comment." (404), and an
edit that is not the article's is "No such edit." (404). A comment is a `comment`
mark in the document plus a row that the web app makes with the mark's id; the
routes are all under `/projects/{project_id}/articles/{article_id}`, and a comment id is unique
within its article (the same id may be used in another).

| Route | Does |
|---|---|
| `GET /comments` | `{comments, proposals, run}`. `comments` are those whose mark is in the current document, oldest first. `proposals` are the edits that are `pending`, `accepted` or `stale` and whose comments are all in the document, oldest first; a rejected edit is not listed. `run` is `{running_job_id, last}`: the id of a run that is waiting or running, or null, and `last`, the newest run that ended, or null |
| `PUT /comments/{comment_id}` | Makes the comment, or changes its words: `{body, quote?, scope?}`. Answers 201 when it was made and 200 when it was there, with the comment. `scope` is `selection` (the default) or `article`, a note on the whole article, see [below](#notes-on-the-whole-article-and-their-revision): its `quote` must be empty or left out (422 "A note on the whole article has no quoted text.", `field: "quote"`), and the scope of a comment cannot change (409 "A note on the whole article cannot become a comment on a passage, or the reverse. Add a new one instead."). `comment_id` must be a UUID in lower case (422 "A comment id must be a UUID.", `field: "comment_id"`). `body` is trimmed and must be 1 to 2,000 characters (422 "Write what the model should do with the text." or "A comment can be up to 2000 characters.", `field: "body"`). `quote` is the selected text, kept up to 2,000 characters and only when the comment is made. An article holds 200 comments: those whose marks are in it, and the notes on the whole article (409 "An article can hold 200 comments. Remove one to add another."). An article keeps 1,000 comments in all, the removed ones included: making a comment past that forgets the ones removed longest ago. New words for a comment make it `pending` again and reject the edits waiting for it; the same words change nothing; new words for a comment whose edit was accepted are 409 "The edit for this comment was accepted. Add a new comment instead.", and for a note whose revision was accepted 409 "The revision for this note was accepted. Add a new note instead." |
| `DELETE /comments/{comment_id}` | Removes the comment. Answers 204. The edits that answered it alone are deleted, whatever became of them; one shared with other comments stays for them. A revision of the article that was waiting to answer a note is discarded |
| `POST /comments/fix` | Asks for edits by the saved model: `{comment_ids}`, a list of up to 50 comments or null for every comment that is waiting (at most the 50 oldest). Answers 202 `{job_id}`; follow it with `GET /jobs/{job_id}/events`. Notes on the whole article are never taken: without names they are left out, and a named one is 422 "A note on the whole article is answered by revising the article." with `field: "comment_ids"`. A named comment must be in the document and `pending`, else 422 "Only comments that are in the article and waiting for an edit can be fixed." with `field: "comment_ids"`; more than 50 names is 422 "Name up to 50 comments to fix at once." with the same field; with none waiting, or `[]`, 422 "There are no pending comments."; 409 "Add a model connection in Settings first." (`field: "connection"`) without a saved connection; 409 "Edits are still being written. Wait for them or stop them." while a run is waiting or running; 409 "Something is still being written for this article. Wait for it or stop it." while a review is; 429 with `Retry-After` after six requests for one article in a minute. Asking takes the article's row lock, so two requests at once are answered one after the other. Nothing is sent to the model until the job runs |
| `DELETE /comments/fix` | Cancels the run that is waiting or running; edits it already stored stay. Answers 204, also when there is none |
| `POST /proposals/decisions` | Records the writer's decisions: `{decisions: [{proposal_id, decision}]}`, 1 to 100, in order. `decision` is `accepted`, `rejected`, `undone` or `stale`. Answers 200 with the same body as `GET /comments`. All or nothing: an edit that is not the article's is 404 "No such edit."; a decision the edit's status does not allow is 409 "Only an edit that is waiting for a decision can be accepted.", "Only an edit that is waiting or out of date can be rejected.", "Only an accepted edit can be undone." or "Only an edit that is waiting for a decision can be marked out of date."; in both cases no decision of the request is kept |

A comment is `{id, body, quote, scope, status, error, created_at, updated_at}`.
`scope` is `selection` or `article`; `quote` is empty for a note on the whole
article. `status` is `pending` (waiting for an edit, or for a revision),
`proposed` (an edit, or a revision, waits for the writer) or `applied` (the writer
accepted it). A note on the whole article has no mark, so it is listed whatever
the document holds. `error` is a sentence from the last attempt
that did not end in an edit, or null.

An edit is `{id, job_id, comment_ids, in_scope, target, original, replacement,
note, unverified_figures, revision_ordinal, status, created_at, decided_at}`.
`target` is `{kind: "range", block_id, start, end, quote, code}` (UTF-16 offsets in
the plain text of one block, as the editor's anchor; `code` is true inside a code
block) or `{kind: "blocks", block_ids, quote, in_place}` (whole blocks in document
order; `quote` is their plain texts joined by a blank line; `in_place` is false
for adjacent siblings and true for blocks that are not, such as two list items).
`original` and `replacement` are Markdown, or raw text when `code` is true;
`replacement` empty deletes the text. For an `in_place` target the replacement has
exactly one Markdown block for each of `block_ids`, in order, and each block is
replaced where it stands, keeping its kind, attributes and id. A range's spaces at
either end are written in `original` and `replacement` literally, and the web
app keeps them. `in_scope` is false for a suggestion about text the comment does
not cover. `note` is a sentence from the model or null. `unverified_figures` are
numbers of the replacement that neither the text, the comment nor the sources
shown state. `revision_ordinal` is the saved revision it was written against.
`status` is `pending`, `accepted`, `rejected` or `stale`; `decided_at` is null
until it is decided. What each decision does to the edit and its comments is in
[comments.md](comments.md#statuses-and-decisions).

The last run is `{job_id, status, finished_at, proposed, stale, failed, skipped,
error}`. `status` is `succeeded`, `failed` or `cancelled`. The four counts are of
comments, and a comment is in at most one: `proposed` those an edit now waits
for; `stale` those an edit was stored for that was already out of date; `failed`
those left with a sentence saying why there is no edit (the model changed
nothing, its answer could not be used, the passage was too long, or its text was
not in the article); `skipped` those not answered because they changed while the
run went on (reworded, answered, removed or detached). For a run that failed or
was cancelled the job has no result, so `proposed` and `stale` count the comments
it stored an edit for and `failed` and `skipped` are 0. `error` is the sentence
the run stopped with, else null: "The edits stopped: " and a reason, or "The edits
stopped because of an unexpected error. Try again." for anything else. A comment
the model proposed no change for has as its `error` "The model proposed no change.
Reword the comment and try again.", or, when the model gave a note, "The model
proposed no change: " and the note.

A run is a job of kind `propose_edits`, with the payload `{comment_ids}`. Its
events are `edits.progress` `{done, total}` after each group of comments, in
groups; `edits.proposed` `{proposal_ids, comment_ids}` after each group whose edits
were stored; and `edits.done` `{proposed, failed, skipped, stale}`, the job's
result, which counts comments. A run that stops on an error fails the job, and its
`error_message` is a sentence for the writer beginning "The edits stopped". A
cancelled job ends `cancelled`.

### Notes on the whole article and their revision

A note on the whole article is a comment with `scope: "article"`; the model answers
the notes with a revision of the whole article, which the writer takes entirely or
not at all ([comments.md](comments.md#notes-on-the-whole-article)). The server
never changes the article: the web app compares the revision with the saved text
and replaces it. The routes are owned through the article, as the draft's are.

| Route | Does |
|---|---|
| `POST /projects/{project_id}/articles/{article_id}/revision` | Asks for a revision by the saved model: `{comment_ids}`, a list of notes (up to 50, 16,000 characters of words together) or null for every note that is `pending` (the oldest that fit). Answers 202 `{job_id}`; follow it with `GET /jobs/{job_id}/events`. A named id must be a `pending` note on the whole article, else 422 "Only notes on the whole article that are waiting for an answer can be revised." and more than the limits 422 "A revision can answer up to 50 notes, 16,000 characters together. Name fewer.", both with `field: "comment_ids"`; with no such note, or `[]`, 422 "There are no notes on the whole article."; an article without text 422 "There is nothing to revise yet."; 409 "Add a model connection in Settings first." (`field: "connection"`) without a saved connection; 409 "Something is still being written for this article. Wait for it or stop it." while a revision, a draft, a run of edits or a review is waiting or running; 429 with `Retry-After` after five requests for one article in a minute. A finished revision still waiting for the writer is discarded first, its notes `pending` again, and the notes asked for are taken after that. Nothing is sent to the model until the job runs |
| `GET /projects/{project_id}/articles/{article_id}/revision` | `{running_job_id, waiting, last}`: the id of a revision that is waiting or running, or null; `waiting`, the finished revision the writer has not decided on, or null; and `last`, the newest revision that ended, or null |
| `DELETE /projects/{project_id}/articles/{article_id}/revision` | Cancels the revision that is waiting or running; nothing is kept of it, and a finished revision that waits for the writer is not touched. Answers 204, also when there is none |
| `POST /projects/{project_id}/articles/{article_id}/revision/decision` | Records what the writer did with the revision that waits: `{job_id, decision}`, `decision` being `accepted` (its notes become `applied`) or `discarded` (its notes are `pending` again). Either way it stops waiting. Answers 200 with the same body as `GET /comments`. 409 "That revision is no longer waiting." when `job_id` is not the revision that waits (it was decided, discarded by a new request or by changing a note, or never existed) |

`waiting` is `{job_id, comment_ids, markdown, words, note, unverified_figures,
revision_ordinal, sources_used, sources_cut, finished_at}`: `markdown` is the whole
revised article; `comment_ids` the notes it answers, oldest first; `note` what the
model says it did or could not do, or null; `unverified_figures` the figures of the
revision that neither the article, the notes nor the sources shown state;
`revision_ordinal` the saved revision of the article it was written from (the web
app tells the writer when the article has changed since); `sources_used` how many
sources had text sent, and `sources_cut` that not all of it fitted.

`last` is `{job_id, status, finished_at, error}`: `status` is `succeeded`, `failed`
or `cancelled`, and `error` the sentence the run stopped with, else null. Among them
"The article is too long to revise in one go. Use comments on parts of it instead.",
"The model proposed no change: " and the model's note (or "The model proposed no
change. Reword the notes and try again."), "The model changed a table of the article, or
added one, and tables are changed by hand. Try again.", "The revision stopped: the notes changed
while the article was being revised." and "The revision stopped: " with any other
reason, or "The revision stopped because of an unexpected error. Try again.". A
revision that did not succeed leaves its notes `pending`.

A revision is a job of kind `revise_article`, with the payload `{comment_ids}`. Its
events are `revision.delta` `{text}`, the next piece of the article part of the
model's answer, as it wrote it (pieces of at least 200 characters or after 0.4
seconds, in order; the model's note is not sent, and `revision.done` does not carry
the Markdown, which is `waiting.markdown`), and `revision.done` `{words,
sources_used, sources_cut}` once it is recorded. The job's result is the `waiting`
body without `job_id` and `finished_at`, and later `decision`. A cancelled job ends
`cancelled`, sends no further event and has no result.

### Editorial review

The writer's model reads the saved article, as an editor would (and what it noted in the
rounds before, with what the writer did about each note, but nothing of the claim check), and answers with a verdict, a summary and notes, each about a passage
it quotes or about the article as a whole ([review.md](review.md)). The server
never changes the article and never writes an edit: the web app makes a comment of
a note the writer accepts, through the comment routes, and tells the server which
one. An article keeps its newest ten reviews, each a round. The routes are owned through the
article, as the draft's are; a note that is not in the article's latest review is "No such
note." (404).

| Route | Does |
|---|---|
| `POST /projects/{project_id}/articles/{article_id}/review` | Asks the saved model for a review: `{brief?, fresh?}`. With `fresh: true` (default false) the editor is not told of the earlier rounds, and the new review replaces them as round 1 once it is recorded (a review that fails or is cancelled leaves them). A `brief` is the writer's line for the editor, up to 500 characters once it is on one line: it is kept for the next review, and an empty one clears it; left out or `null`, the kept line is used. Answers 202 `{job_id}`; follow it with `GET /jobs/{job_id}/events`. 422 "There is nothing to review yet." for an article without text; 422 "The line for the editor can be up to 500 characters." (`field: "brief"`); 409 "Add a model connection in Settings first." (`field: "connection"`) without a saved connection; 409 "A review of this article is already under way. Wait for it or stop it." while a review is waiting or running; 409 "Something is still being written for this article. Wait for it or stop it." while a draft, a revision or a run of edits is; 429 with `Retry-After` after five requests for one article in a minute. A request that is refused keeps the line as it was. Nothing is sent to the model until the job runs |
| `GET /projects/{project_id}/articles/{article_id}/review` | `{brief, running, review}`: the line kept for the next review, or null; `running`, `{job_id}` of a review that is waiting or running, or null; and `review`, the latest review that finished (the highest round), or null |
| `DELETE /projects/{project_id}/articles/{article_id}/review` | Cancels the review that is waiting or running; nothing is kept of it, and the rounds the article already has stay. Answers 204, also when there is none |
| `POST /projects/{project_id}/articles/{article_id}/review/notes/{note_id}/decision` | Records what the writer did with a note: `{decision, comment_id?}`, and answers 200 with the note. `decision` is `accepted` or `discarded`, both for an `open` note (409 "This note has been decided already."), or `reopened`, for a note that was decided (409 "Only a note that was decided can be reopened."). `accepted` needs the `comment_id` of a comment of the article, made first through `PUT /comments/{comment_id}` (422 "Name the comment this note became." when it is missing, and 422 "That comment is not in this article." when there is no such comment in the article, both with `field: "comment_id"`); any other decision with a `comment_id` is 422 "Only an accepted note names a comment." Reopening clears the comment id. The comment is neither made nor removed here, and the article is not touched |

The review is `{id, round, verdict, summary, brief, revision_ordinal,
current_revision_ordinal, created_at, notes}`. `round` is 1, 2, 3 and so on: which round of the writer's work with the editor it is. `verdict` is `ready`, `nearly_ready` or
`not_ready`, and agrees with the weights of the notes (`ready` when none is `must`); `summary` is a few sentences from the editor; `brief` is the line the
editor was given for this review, or null. `revision_ordinal` is the saved revision
of the article the editor read, and `current_revision_ordinal` the one the article is
at now: the article has changed since the review when they differ. `notes` are in the
order the editor gave them, the most important first, at most 30.

A note is `{id, kind, weight, body, scope, quote, target, status, comment_id}`. `weight` is `must` (publication should wait for it) or `could` (the article can be published without it); a note stored before notes were weighed is `could`. `kind` is
`structure`, `clarity`, `language`, `style`, `missing` or `cut`, or `accuracy` for a note that a review written before the editor was told to leave the facts to the claim check stored (the model is no longer offered it). `body` is what to
change and why, written as an instruction the writer could hand on as a comment.
`scope` is `selection` for a note about a passage and `article` for one about the
article as a whole; `quote` is the passage as the article has it, empty for `article`.
`target` is where the passage was found in the revision that was read, in the shape of
an edit's range, `{kind: "range", block_id, start, end, quote, code}` (UTF-16 offsets
in the plain text of one block), and null for `article`. A note about a passage that
was not found in one block of the article is an `article` note whose `body` begins
with `About "…": `. `status` is `open`, `accepted` or `discarded`, and `comment_id` is
the comment an accepted note became, otherwise null; the writer may have removed that
comment since.

A review is a job of kind `review_article`, with the payload `{brief, fresh}`. Its events are
`review.done` `{verdict, notes, unplaced}` once it is recorded, `unplaced` being how
many notes were about a passage that was not found and so became notes on the whole
article. The job's result is `{review_id, round, verdict, notes, unplaced, dropped,
repeated, revision_ordinal}`, `dropped` being how many notes beyond 30 the model gave and
`repeated` how many it gave about a passage the writer had already decided against (they are left out). A review
that stops on an error fails the job, and its `error_message` is a sentence for the
writer beginning "The review stopped: " (or "The review stopped because of an
unexpected error. Try again." for anything unforeseen). A cancelled job ends
`cancelled`, sends no further event and has no result. A review that failed or was
cancelled leaves no row: the rounds the article had stay.

### Traces of model calls (`traces`)

What was sent to the model, what came back and what it cost, for every operation that
called one ([traces.md](traces.md)). Only the user who started the work reads it: an
operation that belongs to somebody else, to nobody, or to another of the user's projects
(on a project's route) is "No such operation." (404), and a call that is not one of the
operation's is "No such model call." (404). An administrator is no exception. The project's
routes and the settings' routes answer in the same shapes; the settings' list covers
every operation of the user, including the ones that belong to no project.

| Route | Does |
|---|---|
| `GET /projects/{project_id}/traces?before=&limit=&job_id=&article_id=` | `{operations, next}`: the project's operations, those of all its articles, newest first. `limit` is 1 to 100, 50 by default (422 otherwise). `next` is the `before` to ask for the page after this one, or null on the last. A `before` that is not a `next` this list gave is 422 "This is not a place in the list. Start again from the top." (`field: "before"`). `job_id` keeps the operations that ran for that job, and `article_id` those that worked on that article (an id that is not one of the project's articles keeps none; one that cannot be an id is 422, `field: "article_id"`) |
| `GET /projects/{project_id}/traces/{operation_id}` | The operation with `calls`, in the order they were made |
| `GET /projects/{project_id}/traces/{operation_id}/calls/{call_id}` | `{call, request, raw_response, parsed_response, truncated}` |
| `DELETE /projects/{project_id}/traces` | Deletes the project's operations and calls and the requests and responses they stored. 204, also when there were none |
| `GET /settings/traces?before=&limit=&job_id=&article_id=`, `GET /settings/traces/{operation_id}`, `GET /settings/traces/{operation_id}/calls/{call_id}` | The same three, over every operation of the user |
| `DELETE /settings/traces` | Deletes all of the user's traces: the projects' that exist, the deleted projects' and what belongs to no project. 204 |

An operation in a list is `{id, kind, status, project_id, article_id, job_id, started_at,
completed_at, duration_ms, call_count, failed_call_count, input_tokens, output_tokens,
error}`. `kind` is what the application named the work: `draft_article`,
`check_claims`, `propose_edits`, `revise_article`, `review_article` or
`test_connection`; a kind a later version adds is returned as stored. `status` is
`running`, `succeeded` or `failed`; `cancelled` is in the contract and is not written: work the
writer stopped is `failed`, with `error` "Cancelled by the writer." or "Cancelled". `project_id` is null for work that
belongs to no project and after the project was deleted. `article_id` is the article the work was
for (a draft, a claim check, a run of edits, a revision, a review); it is null for work that is for
none (a connection test), after the article was deleted, and for what was recorded before articles were
kept apart from projects and was not work on an article. Work of an earlier version on a project's article
is that article's: a project made before articles is now one article, of the same id. `job_id` is the job the work ran
for (the id `POST .../draft`, `.../claims/check`, `.../comments/fix`, `.../revision` and
`.../review` answer), null for a connection test and for everything recorded before
the column existed. `completed_at` and `duration_ms` are null while it runs (and for work a
stopped worker left unfinished). `call_count` counts every call, `failed_call_count` those
that did not end `accepted`, and the tokens add up all of them, the failed ones included; all
are computed in the database, so a page costs the same however long the list. `error` is the
sentence it failed with, else null.

An operation's detail is that and `calls`, each `{id, parent_call_id, attempt_ordinal,
retry_type, outcome, api_type, model, connection_name, template_id, template_version,
input_tokens, output_tokens, cached_input_tokens, reasoning_tokens, started_at,
completed_at, duration_ms, error_message, has_request, has_raw_response,
has_parsed_response}`. `parent_call_id` and `retry_type` are set on a call made because an
earlier one failed (`network`, `rate_limit`, `provider_error`, `invalid_schema` or
`content_repair`) and null on a first attempt; `attempt_ordinal` counts from 1.
`outcome` is `accepted`, `invalid_json`, `invalid_schema`, `truncated`, `refused`,
`timeout`, `provider_error`, `rate_limited` or `cancelled`. `connection_name` is null when
the connection has been removed since, and for the calls of a test of settings that were
never saved. `cached_input_tokens` and `reasoning_tokens` are null when the endpoint did not
say, and are parts of the two totals, not additions to them.

`request` is the request as GroundScribe built it, before an adapter turned it into a body
for its endpoint, so it has one shape for every API type: `{template_id, template_version,
rendered_prompt, template_variables, messages, output_schema, output_schema_version,
provider_config, redacted}`. `messages` is `[{role, content}]` with `role` `system`,
`user` or `assistant`, the last one being the `user` message that carries
`rendered_prompt`; `output_schema` is the JSON schema the answer was asked to follow, null for
prose; `provider_config` is the settings the call was made under (`provider`, `model`,
`structured_output_mode`, `max_output_tokens`, `timeout_seconds`, the retry policy and the rest of what shaped the call);
`redacted` is always true. `raw_response` is a string: the text the model answered, as it
came. `parsed_response` is the object a structured answer was read into, null for prose and
for a call whose answer did not parse. Each is null when it was not recorded (a call that
failed before an answer came has a request only), and `has_*` says which. Secrets were
removed before storing, and `[REDACTED:...]` marks where. A payload over 2 MB is cut and
its entry in `truncated` is true: an object is then returned as a string, the first
2 MB of its JSON text, and a string as its first 2 MB. A payload whose bytes are no longer
in the store is null.

Deleting never removes an operation still marked as running that has had a call recorded, or
began, in the last 1,230 seconds (it may still be written to; a connection test or a job that was
just stopped is one), never touches an
article, source, claim, comment or revision (a revision that names the operation forgets the
name), and leaves the stored bytes for `groundscribe storage prune`.

### Model connection (`settings`)

The signed-in user's own connection: one per user, with no identifier in any
path, so nobody can address another's. How it is stored and used is in
[models.md](models.md#how-a-connection-is-stored-and-used).

| Route | Does |
|---|---|
| `GET /settings/api-types` | `[{id, label, base_url_hint}]`: the API types, in the order to offer them. The hint is an example, never a default |
| `GET /settings/model-connection` | `{connection}`: the connection, or `null` before one is saved |
| `PUT /settings/model-connection` | Creates or replaces the connection. The endpoint is not contacted. Answers the connection |
| `DELETE /settings/model-connection` | Removes it and the user's test results. 204, also when there was none |
| `POST /settings/model-connection/test` | Tests the settings in the form without saving them. Answers `{test_id, report, model_ids}` |

`PUT` takes `{name, api_type, base_url, api_key, keep_api_key, model,
test_id}`. `api_key` is a string or `null`; `keep_api_key` (default false)
keeps the stored key when no key is given; `test_id` is optional. `POST .../test`
takes the same without `test_id`, and `name` is optional. An invalid field is 422
`{detail, field}` with `field` one of `name`, `api_type`, `base_url`,
`api_key`, `model`; a base URL that the installation's endpoint policy refuses is
`base_url`. `keep_api_key` with no saved connection is 409, and so is
`keep_api_key` when the saved key can no longer be read on this server
("The saved key can no longer be read on this server. Enter the key again in
Settings."; sending the key again replaces it), and so is a second
test while one runs for the same user (429 with `Retry-After` above six a
minute).

A connection is `{id, name, api_type, base_url, model, has_api_key,
structured_output_mode, streaming, tested_at, test_report, created_at,
updated_at}`. There is no field for the key. `structured_output_mode`,
`streaming`, `tested_at` and `test_report` are what a test found for exactly
these settings, and are null until one has been saved with them. A report is
`{model, checks, usable, structured_output_mode, structured_output_attempts,
streaming, notes, model_calls, total_ms}`; each check is `{name, status,
detail, needed_for, duration_ms}` with the `status` values `works`,
`not_available`, `failed`, `skipped` and `inconclusive`
([what they mean](models.md#the-connection-test)). `model_ids` is what the
endpoint listed, for a picker; it is not stored and not part of the report.

### Access keys (`settings`)

The signed-in user's own keys, for programs that use [`/mcp`](mcp.md). A key is
addressed by its `id`, and another user's is "No such access key." (404).

| Route | Does |
|---|---|
| `GET /settings/access-keys` | `{keys: [{id, name, prefix, created_at, last_used_at}]}`, oldest first. `prefix` is the key's first characters (`gsk_AbCd`); `last_used_at` is null until first use and kept to within a minute |
| `POST /settings/access-keys` | Makes a key from `{name}` (1 to 80 characters). Answers 201 with the same fields and `key`, the key itself. **This is the only response that ever holds a key**; the server keeps only its hash |
| `DELETE /settings/access-keys/{key_id}` | Revokes it, effective at once. 204 |

A user has at most ten keys (422 "You can have up to 10 access keys. Revoke one
to make another."). A key
stops working when its account is disabled, and is not ended by a change of
password.

### MCP (`/mcp` and `/mcp/uploads`)

Served at the root of the server, where `groundscribe serve` serves `/api` too:
**not under `/api`**, where `/api/mcp` and everything below it are 404, so that there is one address. Authenticated by an access key only; a missing, unknown,
revoked or disabled-account key is 401 `{"detail": "..."}` with
`WWW-Authenticate: Bearer`, and these paths are in no case checked for a session
or a CSRF token. A call body may be at most 16 MB, and an upload 25 MB.

| Route | Does |
|---|---|
| `POST /mcp` | The [Model Context Protocol](https://modelcontextprotocol.io) over Streamable HTTP: stateless, one JSON answer per request, no stream. Tools (they add sources to a project, shared by its articles, and write no article): `list_projects`, `create_project`, `list_sources`, `get_source`, `preview_source_import`, `commit_source_import`, all described in [mcp.md](mcp.md#the-tools). Any other method is 405 |
| `POST /mcp/uploads` | Keeps a file for 24 hours to be named in a preview: `multipart/form-data` with the part `file` (up to 25 MB, in a format that is read). Answers 201 `{upload_id, file_name, size_bytes, content_hash, expires_at}` |

### Document

| Route | Does |
|---|---|
| `GET /projects/{project_id}/articles/{article_id}/document` | The current document, its `etag` and head revision. It only reads |
| `PUT /projects/{project_id}/articles/{article_id}/document` | Saves `{document, base_etag, checkpoint?, force?}` |

Opening answers `{article, document, etag, revision}`. A save names the `etag` it was edited from. The answer is `{etag, revision,
saved_at, article}`; keep the new `etag` for the next save. `article` is the
[article](#articles) as the save left it, with the title the server derived from the first
heading unless the person renamed the article (`title_is_custom`). On 409, show
the person the choice: reload, or keep their text by sending the same save with
`force: true` (the `current_etag` from the 409 may be used as `base_etag`).
Without `checkpoint` the save is an autosave and may update the latest revision
in place; with `checkpoint` or `force`, the save always leaves a revision of its
own. The rules are in [architecture.md](architecture.md#projects-articles-and-revisions).
Saving moves the project's `updated_at` too.

A save or restore also reconciles the article's claims and comments with the new document,
in the same transaction ([claims.md](claims.md)). It never fails because of
them and is never refused for what they say.

### Revisions

Revisions are addressed by `ordinal`, counted from 1 within the article.

| Route | Does |
|---|---|
| `GET /projects/{project_id}/articles/{article_id}/revisions` | Lists them, newest first, without documents |
| `GET /projects/{project_id}/articles/{article_id}/revisions/{ordinal}` | One revision with its document |
| `PATCH /projects/{project_id}/articles/{article_id}/revisions/{ordinal}` | Names it (`{"name": "..."}`, 1 to 80 characters) or clears the name (`null`) |
| `POST /projects/{project_id}/articles/{article_id}/revisions/{ordinal}/restore` | Makes its document current again as a new revision; takes `{base_etag, force?}` like a save and answers `{etag, revision, document, article}` |
| `GET /projects/{project_id}/articles/{article_id}/revisions/{ordinal}/diff?against=` | What changed from this revision to `against` (an ordinal, or `head`, the default) |

A diff is `{revision, against, granularity, identical, only_formatting,
summary, blocks}`. `identical` says the two documents are the same bytes;
`only_formatting` that they are not, yet no block was added, removed, moved or
changed in its text (marks, links, rules, list kinds, heading levels or nesting
differ). Each block has a `change` (`unchanged`, `changed`, `added`, `removed`,
`moved`), its `block_type`, `block_id`, `level` (a heading's, else null) and
`depth` (the quotations, lists and list items around it), `format_changed` (its
type, level or depth differs, whatever its text) and `coarse`, and `segments`
of `{op, text}`. A `delete` segment is text only in `{ordinal}`; an `insert`
segment is text only in `against`. A `moved` block may also have been edited:
its segments say so. A `coarse` block was too long to compare word by word: its
segments are the whole old text as one `delete` and the whole new text as one
`insert`. Words carry the whitespace after them, so a segment may end in a
space.
