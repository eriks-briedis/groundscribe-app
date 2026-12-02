# Traces of model calls

Every time GroundScribe asks a model for something, it keeps what it asked, what the
model answered and what that cost. Nothing is hidden behind a button that says
"working": if a draft, a claim check, a fix, a revision or a review came out strangely,
the call that made it can be read word for word.

This page says what is kept, what is removed before it is kept, who can see it, how long
it stays, how to delete it and what it costs in disk space. The routes are listed at the
end and described in full in [api.md](api.md#traces-of-model-calls-traces).

## What is recorded

One **operation** for each piece of work that calls a model, and one **call** for every
request made to the model on its behalf, the ones that failed and the retries included.

| Operation kind | What it was | Calls |
|---|---|---|
| `draft_article` | A draft | A streamed call |
| `check_claims` | A claim check | Calls to find the assertions, and to judge each group of claims |
| `propose_edits` | Fix comments | One call for each group of comments that overlap |
| `revise_article` | Revise the article for its notes | A streamed call |
| `review_article` | An editorial review | One call |
| `test_connection` | A model connection test | The few small requests the test makes (a model list is not a call to a model and is not recorded) |

An operation says who started it, which project and which article it worked on (a connection
test has neither, and one whose article was deleted afterwards has no article; reading a source
is not a model call and makes no operation), when it started and ended, whether it is still running or succeeded or failed, and, when it
failed, the sentence it stopped with. Work the writer stopped is recorded as `failed`, with
the sentence "Cancelled by the writer." (or "Cancelled"): no operation has the status
`cancelled`, though the contract lists it. The web app shows these as "Model calls", for
a project and, under Settings, for everything.

A **call** says:

- which API type, model and connection it went through (the connection's name is shown
  while it still exists);
- the prompt template and its version;
- tokens in and out, and, where the endpoint says so, how many of the input tokens were
  served from its cache and how many of the output tokens were spent on reasoning
  (tokens only: no prices are kept);
- when it started and how long it took;
- how it ended: `accepted`, or one of `invalid_json`, `invalid_schema`, `truncated`,
  `refused`, `timeout`, `provider_error`, `rate_limited`, `cancelled`, with the
  error message when there is one;
- when it was made after another one failed, which one and why: `network`,
  `rate_limit`, `provider_error`, `invalid_schema` (the model was sent its own
  answer back with what was wrong with it) or `content_repair` (it was sent the repair
  prompt). The first attempt of a call has none.

And three stored payloads:

- **the request**, as GroundScribe built it before turning it into the body for the
  endpoint, so it looks the same whichever API type the connection speaks: the prompt
  template and its version, the variables it was rendered from, the rendered prompt,
  the messages with their roles (`system`, `user`, and `assistant` where the model was
  shown its own earlier answer), the JSON schema the answer was asked to follow, and the
  settings the call was made under (the model, the structured-output mode, the output
  budget, the timeout). The same words sent more than once, as a retry sends them, are
  stored as one file.
- **the raw response**: the text the model answered, as it came, before anything read it.
- **the parsed response**: for a structured call, the answer as the object it was read
  into. A draft or a revision is prose, so it has none.

A call that failed before any answer came has a request and no response.

## What is removed before it is stored

Secrets are taken out *before* anything is written, never afterwards, by the same
redaction that covers the log. A removed value leaves a marker that says why, for
example `[REDACTED:api_key]`, and the rest of the text is left as it was. The following
never reach the store:

- the model API key of the connection: it is registered with the redactor for every call
  made through it, as written and in the other forms an endpoint echoes it in (JSON-escaped,
  URL-escaped, and base64, alone or after `Bearer`), and wherever it is found it is
  replaced by `[REDACTED:secret]`. A form that is none of these, such as a key an endpoint
  cut in two or spelled backwards, is not recognised;
- text that has the shape of a credential: API keys, bearer tokens, `Authorization`
  headers, the password in a URL, cloud access key ids, private key blocks, and the value
  of any `key=value` or `"key": "value"` whose key names a credential (`password`,
  `secret`, `token`, `api_key`, and the like);
- text between the markers `[[CONFIDENTIAL]]` and `[[/CONFIDENTIAL]]`, wherever it is in
  what was sent or answered.

What is *not* removed is the writer's own material: the article, the source passages
and the comments are part of what was sent, and so part of the request. That is the
point of the record. It is also why who can see it matters.

The key itself is never part of a request or a response a person can read: the request
is stored before the endpoint's headers are made, and a response page is built from the
stored payloads and the call's own fields, which have no place for one.

## Who can see it

Only the person who started the work. A trace belongs to the user who owns the operation,
and every query is limited to that user: somebody else's operation, or one that
belongs to nobody, is answered "No such operation." exactly as one that does not exist.
**An administrator has no access to other users' traces**, any more than to their
projects.

## How long it is kept

Until it is deleted. There is no retention setting and nothing removes a trace by
itself, and deleting a project or an article does **not** delete its traces: they stay, with
the project (or the article) cleared, and appear under Settings only (a deleted article's, in its
project's list too).

To delete:

- **A project's traces**, those of all its articles: "Delete traces" on the project's Model calls
  page, or `DELETE /api/projects/{project_id}/traces`.
- **All of one's traces**, including those of projects that were deleted and of work that
  belongs to no project, such as connection tests: `DELETE /api/settings/traces`.

Deleting removes the operations, their calls, and the stored requests and responses of
those calls. It never touches an article, a source, a claim, a comment or a revision.
Two things stay:

- an operation that is still marked as running, and may still be written to: a connection
  test in flight, or a job whose handler is still finishing a call after the job was
  stopped. It is deleted only once it is **stale**: it began, and has had no call recorded
  under it, for more than 1,230 seconds (about 20 minutes). That is a model client's whole
  timeout, 600 seconds, twice (a timeout is retried once), and the longest wait between
  tries, 30 seconds: more than any call, and more than a connection test of at most ten
  calls, can be silent. What a worker that stopped leaves behind is stale in time and goes
  with the rest; one that ended in any way goes at once;
- the stored bytes, until you run `groundscribe storage prune` (below).

A revision that names the operation that produced it keeps the revision and forgets the
name.

## Storage growth and `groundscribe storage prune`

A call stores its request, which holds the text that was sent, so a claim check of a long
article against long sources stores a few tens to a few hundred kilobytes for each call,
and a busy installation keeps all of them. The stored bytes are content-addressed: the
same request stored twice is one file. They are written under the data directory's
`blobs/`, encrypted at rest when `GROUNDSCRIBE_ENCRYPT_BLOBS` is set, and the rows that
describe them are in the database.

Deleting traces removes the rows at once and leaves the files. Files that no row names any
more are collected by

```
groundscribe storage prune           # report how many files nothing refers to
groundscribe storage prune --apply   # delete them
```

A file written or used in the last hour is always kept, so it is safe to run while the
application is running, and a file that another row still names is kept. A person who
wants a trace gone from the disk deletes it, waits an hour and prunes.

## In the web app

**Model calls** is in two places: at the foot of the editor's left panel (and in the **More** menu of an
article's screens on a narrow window or a phone), for the article's project, kept to the article; and under
Settings, **Model calls**, for everything the person owns. The addresses are
`/projects/{projectId}/model-calls` (with `?article={articleId}` when it is kept to one article) and
`/settings/model-calls`, and each operation and call has an address of its own, so that one can be linked to
and the browser's back button goes up a level.

- **The list** has a row for each operation: what it was in plain words (*Draft*, *Claim check*, *Fix
  comments*, *Revise article*, *Review*, *Connection test*; a kind the application does not know is shown as
  stored), when, how long it took, how many calls it made and how many failed, the tokens in and out, and
  how it ended (with the sentence it stopped with, if it failed; a run the writer stopped is *Stopped*, as it is
  recorded as failed with the error "Cancelled" or "Cancelled by the writer."). A project's list shows the work of all its articles. It can be kept to one article (a filter
  above the list, the server's `article_id` filter) and says the title of the article each row worked on, read
  from the project's list of articles, since a row carries only the id; a row for work that belongs to no article, or to one
  that was deleted, has no title. The editor's **Model calls** and **Show model calls** open it for the article being
  edited. Under Settings a row also says which project
  it belonged to, *No project*, or *A deleted project*. Pages of 50 are read with **Load more**. At a phone's
  width the rows are cards.
- **An operation** lists its calls in order. A call made because another one failed hangs under that one
  with the reason in words.
- **A call** shows the model, the connection (or that it was removed since), the prompt template and its
  version, the tokens (and the cached and reasoning ones where the endpoint says), the time and the outcome.
  The request is drawn as the messages with their roles; the output schema, the settings and the template
  variables are behind buttons. The response is the text, and the data read from it. A request stored in some
  other shape (an older one, or one cut at 2 MB) is shown as the text or the JSON it is. Each block has
  **Copy** (over plain HTTP, where the browser will not write to the clipboard, the text is selected and the
  page asks for the copy shortcut) and, where it shows something other than the JSON, **Raw JSON**. Long text
  wraps and scrolls inside its own box; no syntax highlighting is applied, so a payload of megabytes does not
  freeze the page. A cut payload says so, and so does one with a `[REDACTED:...]` marker in it.
- **Delete traces** (on the project's model calls page, for all its articles) and **Delete all traces** (under Settings) ask first, and say that
  the article, sources, claims and comments are not touched and that work still running keeps its record.

The links **Show model calls** next to a draft, a claim check, a fix, a revision or a review open the
project's list kept to that run and to the article (`/projects/{projectId}/model-calls?job={job id}&article={articleId}`), under a line that says so, with
**Show all** to leave it. A job's calls are found by its id: every job that calls a model has exactly one
operation for each time it ran (`job_id` on the operation is the id the job routes give). Jobs of other kinds,
such as reading a source, call no model and have none; a check that has nothing to judge and nothing to find
calls none either. When the list for a job is empty the page says that in a sentence. What was recorded
before this feature existed has no job id, so it is listed but not linked.

The links are where a job's id is known to the page: beside a draft that is ready, placed or failed; at the
foot of the left panel for the claim check that is running or ran last since the page was opened; under the
comments for a run of fixes that has ended; under the notes on the whole article while a revision is written
or after it stopped, and on the banner for one that is ready; and in the Review tab for the review that was
started or followed since the page was opened. The server does not say which job wrote a review that finished
before the page was opened, so that review has no link; it is in the list.

## Routes

All need a signed-in session. The reading routes are plain `GET`s; the two deletes need
the CSRF header like any other change.

| Route | Does |
|---|---|
| `GET /api/projects/{project_id}/traces` | A page of the project's operations, newest first; `?article_id=` keeps those that worked on one article, `?job_id=` those of one job |
| `GET /api/projects/{project_id}/traces/{operation_id}` | One operation with its calls |
| `GET /api/projects/{project_id}/traces/{operation_id}/calls/{call_id}` | One call with its request and responses |
| `DELETE /api/projects/{project_id}/traces` | Deletes the project's traces |
| `GET /api/settings/traces`, `.../{operation_id}`, `.../{operation_id}/calls/{call_id}` | The same three, across everything the user owns |
| `DELETE /api/settings/traces` | Deletes all of the user's traces |

See [api.md](api.md#traces-of-model-calls-traces) for the parameters, the shapes and the
refusals. What is sent to a model, and what it is told, is in [models.md](models.md) and
in the pages of each feature; this page is how to check that it is what those pages say.
