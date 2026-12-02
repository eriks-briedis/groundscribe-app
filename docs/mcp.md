# Adding sources from a coding assistant (MCP)

The material for an article often sits in a repository or a folder on the
writer's computer: notes, result files, a design document. A coding assistant
that can read those files can send them to GroundScribe, instead of the writer
uploading each one by hand. GroundScribe speaks the
[Model Context Protocol](https://modelcontextprotocol.io) (MCP) for this, so
that the assistant is told exactly what can be imported and in what shape, and
does not have to guess.

What it does and does not do:

- It **adds sources to a project**: the originals, unchanged, with where each
  came from. The sources are shared by all the articles of the project. A file that
  changed since the last import becomes a new revision of the same source, so the
  claims that rested on the old text, in any of the project's articles, are marked
  out of date, as when a writer replaces a file in the web app.
- It **never writes, edits or publishes an article**, and it **calls no model**.
  The text is kept in the project and is sent to the writer's own model
  connection only when they draft or check claims, as for any source.
- It shows the writer what will happen **before** anything is added: a preview
  says which items are new, which changed and which are rejected, and the
  assistant is told to show it to the writer before it commits.

The routes for access keys are in [api.md](api.md#access-keys-settings), and
how the pieces fit is in [architecture.md](architecture.md#importing-sources-from-a-program).

## Make an access key

An assistant signs in with an **access key**, not with the writer's password.

1. Sign in to the web app and open **Settings**, then **Access keys**.
2. Type a name that says where it will be used ("Laptop"), 1 to 80 characters,
   and press **Make key**.
3. Copy the key, which starts `gsk_`, with **Copy key**. **It is shown once.**
   GroundScribe keeps only a hash of it, so a key that is lost cannot be shown
   again: revoke it and make another. The panel that shows the key also gives
   the **address to give a client**, this server's `/mcp`, and a **Connect a
   client** configuration with that address and the key in it, each with its own
   copy button. **Dismiss** closes the panel; leaving the page closes it too, and
   the key is not kept anywhere in the browser.

The page lists each key with its name, its first characters, when it was made
and when it was last used ("Never used" until it is). **Revoke** beside a key
asks first and then stops it for good.

A key:

- acts for the person who made it, and for nobody else. Another user's projects
  are "not found" to it, as they are to that person;
- opens `/mcp` and **nothing else**. It does not sign in to the web app and
  does not work on any other route, and a session cookie does not work on
  `/mcp`;
- does not expire. It ends when its owner **revokes** it (Settings, Access keys,
  **Revoke**, or `DELETE /settings/access-keys/{id}`), which takes effect on its very next
  use, or when an administrator **disables the account**. Changing the password
  does **not** end a key: it is not derived from the password, and revoking it
  is its own act;
- shows when it was last used, to within a minute;
- is limited to ten a user.

## Connect a client

The endpoint is `POST /mcp` on the server, for example
`http://localhost:8000/mcp`. It is MCP over Streamable HTTP, **stateless**, with
plain JSON answers: each call stands alone, nothing is kept between calls, and no
stream is opened. Every call carries `Authorization: Bearer gsk_…`.

A client that reads a JSON configuration takes the address and the header:

```json
{
  "mcpServers": {
    "groundscribe": {
      "type": "http",
      "url": "http://localhost:8000/mcp",
      "headers": { "Authorization": "Bearer gsk_…" }
    }
  }
}
```

For Claude Code, one command does the same:

```sh
claude mcp add --transport http groundscribe http://localhost:8000/mcp \
  --header "Authorization: Bearer gsk_…"
```

Another client that supports HTTP servers and custom headers takes the same
two values. In the `serve` arrangement the endpoint is at the root of the
server (`/mcp`), not under `/api` (`/api/mcp` is not served: 404); with the development server
(`uvicorn groundscribe.api.asgi:served_app`) it is at the root of the API
server too. The web app's development server passes `/mcp` on to the API, so the
address the Access keys page shows works there as well.

A request without a key, or with one that is wrong, revoked, or of a disabled
account, is answered `401` with `WWW-Authenticate: Bearer` and a sentence in
JSON. `GET /mcp` is `405` for a client that sends a key.

## What the writer says to the assistant

The assistant is given the server's own instructions when it connects, and each
tool describes itself. The writer only needs to say what to import and where it
goes. For example:

> Add the evaluation results from `results/2026-03/` and the design notes in
> `docs/eval.md` to my GroundScribe project "Notes on a failed retrieval eval".
> Send each file exactly as it is, with its path as the origin, and the commit
> hash as the revision. Show me what the preview says before you commit.

The assistant then lists the projects, previews, shows the writer the preview,
and commits when told to. Sending the same files again later imports only what
changed.

## The tools

All inputs are checked against the schema the server publishes, and all results
are typed (`structuredContent`). A refusal is a tool error with one sentence
saying what was wrong and what to do, for example "No project with that id. Call
list_projects."

Each tool has a title for people and annotations for the client: the three
that list and read, and the preview, are read-only (the preview adds nothing to
the project, but each call stages a batch and answers a new `import_id`, so it is
not marked idempotent); the commit is idempotent and not destructive; no tool
deletes anything.

| Tool | Does | Read-only |
|---|---|---|
| `list_projects` | The caller's projects, newest first | yes |
| `create_project` | A new project with one empty article, for when there is none for this material yet | no |
| `list_sources` | A project's sources, with origin, revision, hash and whether the text is read | yes |
| `get_source` | One source and its extracted text, in pieces | yes |
| `preview_source_import` | What importing a batch would do; adds nothing | yes |
| `commit_source_import` | Imports exactly what a preview described | no; idempotent, not destructive |

### `list_projects()`

`{projects: [{id, title, updated_at, article_count, source_count}]}`: `article_count` is how many
articles the project holds (it may be none), and `source_count` the sources, whatever their role or state.

### `create_project(title)`

`title` is the project's name, 1 to 200 characters, and stays as given: it does not follow the title of an article, which the web app does for a project made there without a name. Answers `{id, title}`. The project is
empty and holds one empty article, and the writer sees it in the web app at once. No tool
writes an article.

### `list_sources(project_id)`

`{sources: [{id, title, origin, format, status, status_detail, char_count,
content_hash, revision, origin_revision, updated_at}]}`

Only sources that are evidence are listed. **An existing draft the writer
brought is theirs and is not shown**, here or by `get_source`, which answers its
id as it answers one that does not exist; an import never matches or replaces
one either. `status` is `processing` while the text is being read, `ready`
when it can be read, searched and checked against, `unreadable` or `failed` (see
`status_detail`). `content_hash` is the SHA-256 of the original, which the
server computes. `revision` counts from 1.

### `get_source(project_id, source_id, offset = 0, limit = 20000)`

The entry above plus `origin_author`, `origin_recorded_at`, `text` (the
extracted text from `offset`, at most `limit` characters, which is at most
50,000), `total_chars` and `truncated`. `limit` is 1 to 50,000 and `offset`
0 or more, as the tool's schema says; a value outside that is refused and not cut.
The text is empty until `status` is `ready`.

### `preview_source_import(project_id, sources)`

`sources` is 1 to 50 items. Each:

| Field | |
|---|---|
| `title` | Required, 1 to 200 characters: what the writer sees in the source list |
| `content` | The original text, verbatim, up to 2,000,000 characters |
| `upload_id` | Or: a file sent to [the upload endpoint](#uploading-a-file). Give exactly one of `content` and `upload_id` |
| `file_name` | With `content`: decides how the text is read, such as `results.csv`, `notes.md` or `run.json`. Default `<title>.md`. It must be a text format; PDF and Word files are sent as uploads |
| `origin` | Where the original lives: a path relative to its repository, a URL or a record reference, up to 1,000 characters. **Strongly recommended.** It is shown to the writer, and the same origin on a later import is recognised as the same source. It is compared as the exact string (after trimming), so use the same form every time for the same original, for example always the path relative to the repository root with forward slashes |
| `origin_revision` | A commit, a record revision or a version label, up to 200 characters |
| `origin_author` | Who wrote or said it, up to 200 characters |
| `origin_recorded_at` | When it was written or recorded, ISO 8601 (`2026-03-04`, `2026-03-04T12:00:00Z`); a time without a zone is read as UTC |

Nothing in `origin`, `origin_revision` or `origin_author` is ever opened,
fetched or used as a path. Control characters are removed.

Each item comes back with an `action`:

| `action` | Means |
|---|---|
| `add` | No source of the project has this origin (without an origin: this title among the sources that have none) |
| `update` | A source with this origin exists with different content. Committing adds a **new revision** of it; claims checked against the old text become out of date. The source keeps the name it has now |
| `unchanged` | It exists with the same content hash, so no revision is added. A source that has **no origin** (added in the web app, or imported without one) and holds exactly these bytes counts as the same source when the item states an origin that no source has, if no earlier item of the call is that source: the preview says `unchanged` with its `source_id`, and committing records the origin on it. A newer `origin_revision`, `origin_author` or `origin_recorded_at` that the item carries is recorded on the current revision at commit; nothing is read again and no claim goes out of date |
| `rejected` | It cannot be imported: `reason` says why and what to change. The other items are still previewed |

Reasons include: no title or a title that is too long, both or neither of
`content` and `upload_id`, an unknown or expired upload, a `file_name` that is
not a text format, empty content, content over the limit, a date that is not
ISO 8601, an origin that is too long, the same origin or title as an earlier item
of the call, and a project that already holds 200 sources.

The answer is `{import_id, project, expires_at, items: [{index, title, action,
reason, source_id, size_bytes, content_hash, format}], counts: {add, update,
unchanged, rejected}, notice}`. `index` is the item's position in `sources`,
counted from 0; `source_id` is set for `update` and `unchanged`. The preview can
be committed for **one hour**. At most 20 previews of a user wait at once: a new
one removes the oldest, with its bytes.

### `commit_source_import(import_id)`

Imports what the preview stored, and nothing sent again. Each item is judged
again against the project as it is now, since it may have changed in the hour:
a source deleted since is added again, one that changed since is updated. The
answer is `{project, items: [{index, title, result, source_id, revision,
reason}], counts: {added, updated, unchanged, skipped, failed}, notice,
url_path}`. `result` is `added`, `updated`, `unchanged`, `skipped` (rejected in
the preview) or `failed` (with a `reason`, for example that the project filled
up). `url_path` is where the writer finds the sources in the web app.

Reading the text of what was added or changed is queued, as for any source:
`list_sources` shows `processing` and then `ready`. Imported sources are always
evidence, not drafts.

Committing the same `import_id` again returns the same result and adds nothing,
so a call that was not answered can be repeated. An unknown, expired or
another user's `import_id` is "That preview has expired or does not exist. Call
preview_source_import again."

## Uploading a file

For a file that is large, or a PDF or Word file, pass the file itself instead of
its text, so that it does not have to pass through the assistant's own output.
The assistant sends it with any HTTP client, then names it by `upload_id` in a
preview:

```sh
curl -H "Authorization: Bearer gsk_…" -F file=@results/run-7.pdf \
  http://localhost:8000/mcp/uploads
```

```json
{
  "upload_id": "2f6c…",
  "file_name": "run-7.pdf",
  "size_bytes": 48211,
  "content_hash": "9b1d…",
  "expires_at": "2026-03-05T12:00:00Z"
}
```

`POST /mcp/uploads` takes `multipart/form-data` with the part `file`, up to
25 MB, in a format the application reads (`.md`, `.markdown`, `.txt`, `.csv`,
`.tsv`, `.pdf`, `.docx` and the other plain-text extensions in
[sources.md](sources.md#what-can-be-added)). An empty file, one in another
format and one over the limit are refused with a sentence. The file is kept for
**24 hours**, and only its owner can name it.

## Limits

| What | Limit |
|---|---|
| Items in one preview | 1 to 50 |
| Text of one item | 2,000,000 characters |
| One call to `/mcp` | 16 MB; send larger material as uploads |
| An uploaded file | 25 MB |
| Sources in a project | 200 |
| A preview can be committed | 1 hour |
| Previews waiting for one user | 20; a new one removes the oldest |
| An upload is kept | 24 hours |
| Staged for one user (uploads and the text of previews) | 200 MB |
| Access keys for one user | 10 |
| `get_source` text per call | 50,000 characters |

Staged data that has expired is removed when anyone next stages something.
What has been committed is in the project's sources; the staged copy of its
bytes is released at the commit.

## Security

- **A key is a credential.** Whoever holds one can, as its owner, read the names,
  origins and text of the sources in all that person's projects, make projects,
  and add and change sources. It cannot read or change an article, a claim, a
  comment, the model connection or any account, and it cannot delete anything.
  What was added can be removed in the web app.
- **Keep keys out of repositories and chat.** Put the key where the client keeps
  its secrets. If one is exposed, revoke it in Settings: nothing else has to
  change.
- **Use HTTPS beyond `localhost`.** The key travels in a header on every call.
  [installation.md](installation.md#6-behind-https) has proxy configurations;
  the proxy must pass the `Authorization` header on and allow bodies of the sizes
  above for `/mcp`.
- **The key is never in a URL, a log or a response.** The server's request log
  does not record headers; the key is stored only as a hash; the only response
  that holds one is the one that made it. A test searches every log line,
  response, table and stored file after a run that uses keys.
- **Any host name works.** The protocol library's default accepts only
  `localhost` as the host of a request, to stop a web page from reaching a local
  server by DNS rebinding. An installation is reached by whatever name its owner
  chose, so that check is off. The attack it prevents needs a credential the
  browser sends by itself, and `/mcp` has none: no cookie is read there, and a
  page cannot add an `Authorization` header to a request it makes to another
  origin.
- **Nothing is sent to a model.** The feature calls none.
