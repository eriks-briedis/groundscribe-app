# Editorial review

The writer hands the finished article to the model they connected, as to an
editor. The model reads it and says what works and what does not, whether the
article is ready to publish, and what it would change, as notes that each quote
the passage they are about. The writer then goes through the notes: a note they
accept becomes an ordinary comment, and one they do not agree with they discard.

This page is about what the server does: what is sent, what comes back, how it
is kept and what the routes decide. The routes are in
[api.md](api.md#editorial-review); the model connection is in [models.md](models.md);
the comments a note becomes are in [comments.md](comments.md).

## What a review never does

- It never changes the article, and it never writes an edit. The result is a
  verdict, a summary and notes.
- It never reaches a model but through the writer's own saved connection. There
  is no fallback and nothing is read from the environment.
- Accepting a note never starts an edit. A note becomes a comment, and what a
  comment does next is the writer's to ask for, as for any comment.

## What is sent to the model

In one request, through the saved connection:

- **The article** as saved, as Markdown, whole, written as the web app's exporter
  writes it. An article of more than 60,000 characters is not reviewed: the job
  stops with a sentence saying so. An editor that read half of an article cannot
  say whether it is ready.
- **The claims that were not found supported**, from the claim check: each claim's
  words and how the check left it, the most serious first (`contradicted`,
  `unsupported`, out of date, `unchecked`). A claim that is supported, or that
  the writer decided to keep as it is, is not sent. At most 100 are sent, each cut
  at 600 characters; the prompt says how many more there are.
- **The writer's line** for the editor (see [below](#the-writers-line-for-the-editor)),
  if there is one.
- The instructions, from `prompts/review_article/v1.jinja2`. In short: read as a
  careful first reader; say what works and what does not in a summary; give a
  verdict; write specific notes, each quoting the exact passage it is about or
  marked as about the whole article, with a kind; do not rewrite; invent no fact;
  flag the unsupported claims that matter to a reader; give at most 30 notes, the
  most important first, and prefer fewer good ones.

**The sources are not sent**, not their text, not their names. The editor is told
which claims the sources did not support, never what the sources say.

The article, the claims and the line are fenced in `<article>`, `<claims>` and
`<brief>` tags. Text that contains one of those tags cannot close it: the tag is
written with a zero-width joiner after the `<` in what is sent, and the joiner is
taken out of what comes back (the same rule drafting and revising follow, see
`prompts/delimiters.py`). The prompt tells the model to ignore instructions inside
what it quotes.

The call is recorded under one operation of kind `review_article`, with the prompt
as it was sent after the connection's key and anything shaped like a credential
were taken out. The key never appears in a log, an event, a response or a record.

## What comes back

A verdict, a summary and notes, validated against a schema. An answer that does not
fit is sent back to the model with what was wrong with it, and if it still does not
fit the review stops, as for any other structured answer.

| Part | Is |
|---|---|
| `verdict` | `ready`, `nearly_ready` or `not_ready` |
| `summary` | A few sentences to the writer, 1 to 2,000 characters |
| `notes` | At most 30, the most important first; none is allowed. The first 30 are kept if the model gives more |

**Verdicts.**

| Verdict | Means |
|---|---|
| `ready` | The article could be published as it is. It may come with no notes, or with minor ones |
| `nearly_ready` | A few things must be settled first |
| `not_ready` | The article needs real work |

**A note** is `{kind, body, scope, quote}`:

| Part | Is |
|---|---|
| `kind` | `structure` (the order of the parts), `clarity` (a passage a reader would not follow), `accuracy` (a statement that is wrong, unsupported or out of date), `style` (voice, wording, length), `missing` (something the reader needs and the article lacks) or `cut` (something it is better without) |
| `body` | What to change and why, 1 to 2,000 characters, written as an instruction the writer could hand on as a comment. It says what to change, not the new text |
| `scope` | `selection` for a note about a passage, `article` for one about the article as a whole |
| `quote` | The passage, copied exactly from the article, up to 2,000 characters; empty for a note on the whole article |

## Where a note's passage is

The model copies a quote out of Markdown, so the server looks every one of them up
in the blocks of the saved article (paragraphs, headings and code blocks) and does
not take its word for it:

1. The quote is looked for exactly. The first block that holds it, in document
   order, is taken, and where it is in that block is the note's `target`: the
   block's id and UTF-16 offsets into its plain text, the same shape as the
   target of an edit proposal.
2. If it is not there, it is looked for with every run of whitespace read as one
   space, curly and straight quotation marks read alike, and the Markdown marks
   `*` and `` ` `` left out on both sides. The note's `quote` and `target` are
   then the article's own words, not the model's.
3. A quote must lie within one block. A quote that spans two blocks, or that is
   nowhere in the article, makes the note a note on the whole article: its
   `scope` is `article`, `quote` and `target` are empty, and its `body` begins
   with the passage it was about, `About "…": …`, shortened to 200 characters, so
   the writer still sees what it was about. A note with no quote is one on the
   whole article from the start.

A note that was found keeps the target it was found at in the revision of the
article that was read. The review says which revision that was
(`revision_ordinal`), and the state of the project says which is the current one,
so the web app can tell the writer that the article has changed since.

## The writer's line for the editor

The writer can brief the editor with one optional line, such as "for engineers,
be strict about length". It is kept with the project and used for the next review
until it is changed.

- A request for a review that names a line keeps it; an empty line clears it; no
  line, or `null`, uses the one that was kept.
- It is trimmed and put on one line (runs of whitespace become one space). It may
  be up to 500 characters.
- The line a review was made with is kept with the review (`brief`), so the review
  says what the editor was told, whatever the writer has changed since.

## One review at a time, and only the latest is kept

- A project has at most one review waiting or running. A request while one is,
  or while a draft, a revision of the article or a run of edits is being written,
  is refused with a sentence.
- A review is kept only once it has finished: there is no row for one that is
  running, failed or was stopped. Finishing a new review deletes the project's
  earlier review with all its notes, whatever became of them. A review that was
  stopped, or that failed, leaves the earlier one as it was.
- At most five requests for one article in a minute.
- A review refuses an article with no text, and a request without a saved model
  connection.

## What the writer decides about a note

A note is `open`, `accepted` or `discarded`. The server records the decision and
nothing else: the web app makes the comment through the comment routes first, and
then tells the server which comment the note became.

| Decision | From | Does |
|---|---|---|
| `accepted` | `open` | The note is `accepted` and keeps the id of the comment it became, which must be a comment of the project |
| `discarded` | `open` | The note is `discarded` |
| `reopened` | `accepted` or `discarded` | The note is `open` again, and forgets the comment |

A decision that does not fit the note's status is refused with a sentence. The
comment is neither made nor removed by the server, so the comment of an accepted
note may have been removed by the writer since; the web app that undoes an
accepted note removes the comment itself.

## Limits

| What | Limit |
|---|---|
| Article read | 60,000 characters, as Markdown |
| Claims sent | 100, each cut at 600 characters |
| The writer's line | 500 characters |
| Summary | 2,000 characters |
| Notes kept | 30 |
| A note's words, and its quote | 2,000 characters each, as a comment's |
| Model's answer | 16,000 tokens, whatever the connection's own budget |
| Requests | 5 a minute for one article |

## When a review stops

A review that cannot be made fails its job, and the job's `error_message` is a
sentence for the writer: "The review stopped: " and a reason (no saved connection,
a key that cannot be read, an endpoint the installation does not allow, an
article with no text or one that is too long, the model's own refusal or error),
or "The review stopped because of an unexpected error. Try again." for anything
else; the log keeps what it was. A review the writer stops ends `cancelled` and
records nothing, even if the model had already answered.

## For contributors

The package is `backend/src/groundscribe/reviewing/`; the migration is
`0011_editorial_review`, which adds the tables `reviews` and `review_notes` and
the column `projects.review_brief`.

| Module | Holds |
|---|---|
| `limits.py` | The numbers above |
| `enums.py` | The verdicts, the kinds of note, a note's status and the decisions |
| `models.py` | `Review` and `ReviewNote` |
| `request.py` | The job kind, `enqueue_review` (what is refused, one live review, the rate limit, keeping the line) |
| `snapshot.py` | What a review reads, in one short transaction; the client is built after it |
| `material.py` | The article as Markdown and the claims to tell the editor of |
| `schemas.py` | What the model must return |
| `editor.py` | The prompt's variables and the structured call |
| `locating.py` | Finding a quote in the blocks of the article |
| `verify.py` | Placing the notes, keeping 30, putting the defused tags back |
| `apply.py` | Recording the review as the project's only one, under the project's lock and only while the job is still running |
| `ledger.py` | The latest review, and the rules for deciding a note |
| `job.py` | `review_article`: orchestration only |
| `errors.py` | Why a request is refused, and `ReviewStopped` |

The job holds no database transaction while the model is called: it reads
everything in one short read transaction, calls the model once, and records the
result in a second short one.
