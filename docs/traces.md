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

An operation says who started it, which project it worked on (none for a connection test),
when it started and ended, whether it succeeded, failed or was cancelled, and, when it
failed, the sentence it stopped with. The web app shows these as "Model calls", for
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

- the model API key of the connection (it is registered with the redactor for every call
  made through it, so it is removed in whatever form an endpoint quoted it);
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
itself, and deleting a project does **not** delete its traces: they stay, with the
project cleared, and appear under Settings only.

To delete:

- **A project's traces**: "Delete traces" on the project's Model calls page, or
  `DELETE /api/projects/{project_id}/traces`.
- **All of one's traces**, including those of projects that were deleted and of work that
  belongs to no project, such as connection tests: `DELETE /api/settings/traces`.

Deleting removes the operations, their calls, and the stored requests and responses of
those calls. It never touches an article, a source, a claim, a comment or a revision.
Two things stay:

- an operation whose job is still waiting or running, because the job is still recording
  under it (one left "running" by a worker that stopped is deleted);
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

## Reading them

"Model calls" is in the editor's left rail and under Settings. A list shows one row for each
operation: what it was, when, how long, how many calls (and how many failed), tokens, and
how it ended. An operation shows its calls in order, with each retry under the call it
retries. A call shows the request as messages, the response as text and as parsed data, each
with a Copy button and a raw JSON view. A payload larger than 2 MB is cut and says so.

The links "Show model calls" next to a draft, a claim check, a fix, a revision or a review
open the project's list for that job. A job's calls are found by its id: every job that calls
a model has exactly one operation for each time it ran (`job_id` on the operation is the id
the job routes give). Jobs of other kinds, such as reading a source, call no model and have
none; a check that has nothing to judge and nothing to find calls none either. What was
recorded before this feature existed has no job id, so it is listed but not linked.

## Routes

All need a signed-in session. The reading routes are plain `GET`s; the two deletes need
the CSRF header like any other change.

| Route | Does |
|---|---|
| `GET /api/projects/{project_id}/traces` | A page of the project's operations, newest first |
| `GET /api/projects/{project_id}/traces/{operation_id}` | One operation with its calls |
| `GET /api/projects/{project_id}/traces/{operation_id}/calls/{call_id}` | One call with its request and responses |
| `DELETE /api/projects/{project_id}/traces` | Deletes the project's traces |
| `GET /api/settings/traces`, `.../{operation_id}`, `.../{operation_id}/calls/{call_id}` | The same three, across everything the user owns |
| `DELETE /api/settings/traces` | Deletes all of the user's traces |

See [api.md](api.md#traces-of-model-calls-traces) for the parameters, the shapes and the
refusals. What is sent to a model, and what it is told, is in [models.md](models.md) and
in the pages of each feature; this page is how to check that it is what those pages say.
