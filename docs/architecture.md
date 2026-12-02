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
app everywhere else, and the worker in a thread of its own. This is what the
container runs.

The parts can also run apart. `groundscribe serve --no-worker` with one or more
`groundscribe worker run` processes moves the jobs out of the serving process.
In development `scripts/dev.sh` runs the API with reload, a worker, and Vite,
which serves the web app and proxies `/api` to the API with the prefix removed.
The API's own routes therefore have no `/api` prefix in either arrangement, and
one build of the web app works in both.

This page describes the code as it is. Accounts, projects with their articles and the
editor, sources, claims and their checking, drafting, comments with proposed edits,
version history and export are all reachable from the browser. The job queue runs six kinds of
job: reading a source's text, checking an article's claims, drafting an article,
proposing edits for the writer's comments, revising the whole article and reviewing
it as an editor. The five that call a model use the writer's saved connection and no
other. Drafting returns Markdown and an accepted
edit is a decision the browser reports: the server never changes the article, the
web app does, and the ordinary save stores it. Export is made in the browser from
the document and the claims it already has; the server has no export route.

## Backend packages

All under `backend/src/groundscribe/`.

| Package | Responsibility |
|---|---|
| `config` | Reading a checkout's `.env` file into the environment |
| `db` | Engine and session set-up, transaction helpers, column types, the lock for rules that span rows |
| `domain` | The table every stored piece of content has a row in (`ArtifactSnapshot`) and its types |
| `accounts` | Users, sessions, access keys, one-time links, sign-in throttling, the ownership rule |
| `storage` | Content-addressed blob store and immutable snapshots on top of it |
| `document` | Reading the article document: validation, plain text, annotations, diff, Markdown for the whole article, a table, a block or part of one |
| `projects` | Projects, their articles (making, renaming, copying, deleting, finding), the revisions of an article, saving and restoring, and which articles rest on which sources (`reliance`) |
| `sources` | Files and pasted text a writer supplies: stored originals, extracted text with its locations, search, the choice of source text a model is shown within a budget (`passages`, `selection`), the tables a writer can build from them and whether a table of the article is out of date (`tables`, `pipe_tables`, `table_links`) |
| `importing` | Importing a batch of sources a program sends: previewing it against the project, staging what was previewed, committing exactly that through `sources` |
| `mcp_server` | The MCP endpoint a program uses to do that: the tools, the server and its instructions, what the tools answer |
| `jobs` | Durable job queue (the last ended job of a kind, and an article's rate limit for one), worker loop, job event stream, how a stopped job is worded for the writer (`stopped`), how a streamed answer is paced (`pacing`) |
| `claims` | The record kept for each claim: its state, linked passages and history, the rules that change a state when a sentence or a source changes, linking and resolving by the writer, and reconciling the claims with a saved document. It calls no model and enqueues no job |
| `checking` | The `check_claims` job: finding the factual assertions of an article, judging each claim against passages of the sources with the writer's model, and recording the results without overwriting newer text |
| `drafting` | The `draft_article` job: choosing the source text to send, asking the writer's model for a first draft in Markdown and passing its text on as it arrives, without touching the article |
| `comments` | The writer's comments on selected text and notes on the whole article, and the edits proposed for the comments: the tables, reconciling comments with the document on save, the writer's decisions about proposals |
| `editing` | The `propose_edits` job: locating each comment's text, grouping comments that overlap, asking the writer's model for an edit for each group, verifying the answer against the article, and storing it as a proposal without touching the article |
| `revising` | The `revise_article` job: asking the writer's model for the whole article revised to answer the notes on it, checking the answer, keeping the revision for the writer's decision, without touching the article |
| `reviewing` | The `review_article` job: asking the writer's model to read the article as an editor would, as writing and not as a matter of fact (it is not told what the claim check found), keeping its verdict, summary and weighed notes (each review a round, the newest ten of an article), telling the next round what the earlier ones found and what the writer did about it, finding the passage each note quotes in the article's blocks, and recording the writer's decisions about the notes, without touching the article |
| `llm` | Model client protocol, clients per API dialect, structured and streamed generation |
| `connections` | A user's model connection: the stored endpoint with its encrypted key, checking the form, running and keeping a test, building a target from it |
| `prompts` | Loader for versioned prompt templates, and the defusing of a prompt's tags in the text it quotes (`delimiters`) |
| `provenance` | Record of each operation and every model call it made, redacted on the way in; reading them back for their owner (`traces`) and deleting them by hand (`removal`) |
| `privacy` | Encryption at rest for stored content and secrets |
| `observability` | Structured, redacted logging |
| `api` | HTTP application, dependencies, contract export |
| `app` | Wiring: builds the runtime the API and worker share; runs migrations |
| `paths` | Where files are found: the data directory, and what ships with the code |
| `prose` | What a sentence, a paragraph and a word are |
| `cli` | The `groundscribe` command: `serve`, `worker run`, `db upgrade`, `users`, `storage prune`, `contracts export`; each one that opens the data directory takes `--data-dir`, and those that only use what is there refuse, with one sentence, where there is no database |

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

Timestamps are stored with their zone (`TIMESTAMP WITH TIME ZONE` on
PostgreSQL) and are always UTC in the code.

A rule about several rows ("exactly one first administrator", "at least one
administrator who can sign in", "at most five password checks") cannot be held
by a row lock. Such a rule is checked and written under `db.serialise`, which
lets one transaction at a time through: an advisory lock on PostgreSQL, the
write lock a writing transaction already holds on SQLite. A unique constraint
that still refuses a row, because two requests made the same thing at once, is
answered with 409.

The test suite runs on either database
([development.md](development.md#backend-tests)); CI runs it on both.

## Content store

Bytes are stored once under their SHA-256 hash in the blob store. Today those
are document revisions and the files of sources (as uploaded, and as extracted
text), what a program has staged for an import until it is committed or expires,
and the provenance recorder stores model requests and responses the same way. A *snapshot*
row points at a blob and records its type and size. Snapshots are write-once:
a change is a new snapshot, which is what makes version history and restore
cheap.

A blob is written to a temporary file of its own, flushed to disk and moved
into place, so the same content saved twice at once is stored once and whole.
Nothing deletes a blob when its snapshot row goes, because another row may
share it; `groundscribe storage prune` removes the ones no row names (and
never one written or used in the last hour, which a save still in progress may
be about to name).

Setting `GROUNDSCRIBE_ENCRYPT_BLOBS` encrypts blobs at rest. `SecretBox`
encrypts small secrets for a database column with a separate key; it is there
for the model API keys that users save in their model connections
(`connections`); a key it cannot decrypt, because the key directory it was
encrypted with is gone, is reported to the writer as "The saved key can no
longer be read on this server. Enter the key again in Settings." Keys live in the key root or are supplied by environment variable,
and several keys can be listed to rotate them. The key root defaults to
`keys/` inside the data directory, next to what the keys protect; keeping it
elsewhere is what makes a copy of the data unreadable on its own
([installation.md](installation.md#3-where-data-lives-backup-and-restore)).

## The article document

An article is one JSON document: the editor's own tree, stored unchanged and
described in [document-format.md](document-format.md). The `document` package
reads it on the server. It is pure functions over that JSON, with no database
and no clock:

| Function | Gives |
|---|---|
| `validate` | The document, or `InvalidDocument` naming the place and the rule |
| `blocks` | The text blocks in order: id, type, plain text, nesting depth. A table cell is one, in the order of its table |
| `table_nodes`, `table_texts` | The tables of the document (top level only), and the plain text of each cell of one |
| `extract_annotations` | Claims and comments, as the editor's `extractAnnotations` lists them |
| `extract_pieces` | Every unbroken stretch of each claim or comment, in order, where `extract_annotations` places only the first |
| `markdown.block_markdown`, `range_markdown`, `marked_markdown` | The Markdown of a text block, of part of one, or of one with a passage marked in its place; ported from the web app's Markdown writer, for text blocks alone |
| `markdown.table_markdown` | The Markdown of a table: a pipe table, whole. `document_markdown` writes it in its place among the blocks |
| `without_annotations` | A copy of a document with every claim and comment mark taken off, for the article that copies another's text |
| `title_of`, `word_count`, `plain_text` | What a list of articles shows |
| `canonical_bytes`, `parse` | The one byte form a document is stored and hashed in |
| `diff.diff` | What changed between two documents, by block and by word |

Validation is strict: a node or mark type the schema does not have is refused,
never stored, because nothing downstream would know what to do with it. It
also refuses a document over 2 MB or nested more than 100 levels deep, and a table
that is not a header row and equal rows of 1 to 12 columns and at most 100 data rows,
or whose `align` or `origin` do not fit its columns and rows. The
message is a sentence a writer can read, ends with the place in parentheses
(`The article contains a kind of content the editor does not have, 'image'
(doc.content[2]).`) and never repeats the text.

Offsets in anchors and annotations count UTF-16 code units, as the editor
does. `document.utf16` converts between those and Python string indexes.

A table cell holds inline text directly and carries an `id`, so it is a text block
of the schema (`TEXT_BLOCKS`): `blocks`, annotations and pieces, the diff and the
block lookups of the jobs all find cells with no code of their own, and a comment
on text in a cell is anchored like any other. The jobs that edit or scan text each
decide what a cell is to them: see [tables.md](tables.md#what-the-models-see-and-what-they-cannot-do).

The fixtures in `backend/tests/fixtures/documents/` hold a document next to
the blocks, annotations, title and word count expected of it. They are written
by hand from the format description, and the same fixture files are read by
the backend tests and by a web test (`frontend/src/editor/fixtures.test.ts`).

## Projects, articles and revisions

A **project** belongs to one user and holds two things: its **sources**, which all its
articles share, and its **articles**. It has a name of its own (`title`), set when it is
made and changed only by renaming it, and it may have no article at all (after the last was
deleted). An **article** is one document of the project. Its document is kept as a
line of revisions numbered from 1 within the article. Each revision points at a snapshot holding
the document's canonical JSON, and records how it came about (`created`,
`autosave`, `saved`, `restored`; the enum also holds `model_draft` and `model_edit`,
which nothing writes: the web app saves a draft or an accepted edit as an ordinary
save), an
optional name and its word count. The article row points at its current
revision, the *head*, and carries that document's hash as `document_etag` and the writer's
line for the editor of a review (`review_brief`).

Everything that describes one article hangs from it, not from the project: its revisions,
claims, comments, edit proposals, reviews and review notes (all `article_id`, with the
database deleting them with the article), and the jobs that work on it. A job or an operation
(a trace) names the project it was for, and the article when it was work on one (`article_id`;
reading a source and testing a connection have none), and keeps both when the article or the
project is deleted, with the deleted one cleared. Sources, their revisions and segments, the
batches a program stages, and access are the project's.

An article reached through a route is found by `api.project_access.owned_article`: the
project through the ownership rule (a project that is not the signed-in user's is "No such
project."), then the article in that project (`projects.access.article_in_project`: one that
does not exist or is in another project, of the same user or not, is "No such article."). A
job that works on an article long after the request finds it by `projects.access.article_of_user`,
and finds nothing when the article is gone.

**Saving** (`projects.saving`) needs no model, no score and no approval.

1. The document is validated, serialised and hashed before the database is
   touched, so the transaction that follows is short.
2. If the hash equals the article's etag, the text is already stored: nothing
   is written.
3. Otherwise the save must name, as `base_etag`, the etag of the document it
   was edited from. If the article has moved on (another tab saved), the save
   is refused with 409 and the current etag and revision. The client offers to
   reload, or to keep its own text by sending it again with `force`. Nothing is
   overwritten silently.
4. An **autosave** replaces the head revision's document in place when the
   head is itself an unnamed autosave created less than ten minutes ago
   (`AUTOSAVE_WINDOW`) and the save continues from it (`base_etag` is
   current); otherwise it adds a revision. A forced save always adds a
   revision, even when it names the current etag as "keep mine" does after a
   409, so the text it writes over stays in the history. A writing session
   therefore leaves a recoverable revision at least every ten minutes, without
   one per pause in typing. The window runs from when the revision was created,
   so steady typing cannot keep one revision alive for hours.
5. A **checkpoint** (the person pressed save) always leaves a `saved` revision.
   A revision of any kind but `autosave`, or one with a name, is never updated
   in place.

A save takes the article's row lock first (on SQLite, the database's write
lock), so two saves to one article run one after the other and the second sees
what the first wrote. It also moves the project's `updated_at`, which orders the user's
projects, to the time of the save.

Whoever writes an article takes the project's row first and the article's second
(`projects.locks.lock_article`), and whatever else a transaction locks in a project
(its sources, the articles a source change reaches) after the project's. Deleting a
project takes its row and then its articles' and sources', and a writer that took
the article first and then wrote something that names the project (a save moves the
project's `updated_at`, a job says which project it is for) would wait for a row the
deletion holds while the deletion waited for its own: PostgreSQL would end one of them
with a deadlock. A row that was deleted meanwhile is "not found" where it is locked
(`db.lock_row`). Deleting a project or an article takes that lock before it cancels the
jobs of the project or article, so work asked for at the same moment is either before the
deletion and cancelled with it, or after it and finds nothing.

A row lock taken only to make work on that row run one at a time is PostgreSQL's
`FOR NO KEY UPDATE` (`db.lock_row`), not `FOR UPDATE`. A source and an article
are locked in opposite orders by replacing a source and by a check that writes a
link, and every row written with a foreign key takes a share of the row it points
at: with `FOR UPDATE` on both, each would wait for the other. This weaker lock
conflicts with itself, which is the serialising, and not with those shares.

**Restoring** a revision adds a new head of kind `restored` holding that
revision's document. History is only added to: the restored revision and
everything after it stay where they are, so a restore can itself be undone. It
takes a `base_etag` like a save, so work saved from another tab is not replaced
unseen.

**Titles.** An article's title is its own field. Until the person renames the
article it follows the document's title on every save: the first level-1
heading, else how the text begins. `title_is_custom` says which, and a save
or restore answers with the article, so the client shows the title the server
derived. A project's name follows its oldest article's title
(`projects.titles.follow_oldest_article`) until the person has named the project: by giving
it a title when it was made, or by renaming it (`title_is_custom` of the project). When
the oldest article is deleted it follows the next oldest, and with no article left it keeps
the name it has.

**Naming** a revision takes the article's row lock too, before it reads the
revision, so a save cannot replace the document of a head that is being named.
Opening a document only reads: it writes nothing and does not wait for a
writer.

**Making an article** (`projects.articles.ArticleLibrary`) gives it a first revision of kind
`created`: an empty page, a document it is given, or the current text of another article (**copying**). A
copy has the original's title and ` (copy)` as its own (so it stops following its document), no
version history, and no claims, comments or reviews; since they are not copied, the claim and
comment marks are taken off its text (`document.without_annotations`), while a table keeps its `origin`,
so it still says which source it came from.

**Deleting** an article first cancels its jobs that are waiting or running, then deletes it, and
the database deletes its revisions, claims, comments, edit proposals, reviews and notes with it;
the snapshot rows of its revisions go too. Sources are not touched. **Deleting** a project does the same for
every article, and for the sources and the batches staged for it. Jobs and operations that named
the article or the project stay, with what was deleted cleared (their traces stay readable, under
Settings, until the user deletes them: [traces.md](traces.md)). Stored bytes are content-addressed
and may be shared, so they are left in place until someone runs
`groundscribe storage prune`.

**Which articles rest on a source** (`projects.reliance`) is worked out when asked, from the
claims marked in each article that are linked to the source and the tables of each article's
head document that have it as their `origin`. It is information shown beside a source and
before it is removed, and it holds nothing back.

**Comparing** two revisions (`document.diff`) pairs blocks by id, then pairs
the rest by their text, and marks each block unchanged, changed, added, removed
or moved. A changed block is compared word by word, each word with the
whitespace after it. A block whose text is the same but whose type, heading
level or nesting depth differs is `changed` with `format_changed`; the diff
says whether the documents are `identical` and whether they differ in
`only_formatting` (marks, links, rules, list kinds), which no block's text
shows. The cost is bounded: above 200,000 characters the comparison stops at
whole blocks and says so (`granularity`), and a pair of blocks whose token
counts multiply to more than `WORD_DIFF_BUDGET` (1,000,000) is shown as one
deletion and one insertion and marked `coarse`.

### Unsaved text in the browser

Text that has not reached the server is also kept in the browser, so that a
failed save, an ended session or a closed tab loses nothing. The code is in
`frontend/src/screens/editor/` (`localBackup.ts`, `backupKeys.ts`,
`tabId.ts`, `documentSaver.ts`, `openForEditing.ts`).

**What is stored, and where.** One entry in `localStorage` per user, article
and tab, under `groundscribe:unsaved:<userId>:<articleId>:<tabId>`, holding
`{version: 2, baseEtag, document, storedAt}`: the document, the etag of the
server's document it was edited from, and the time. The tab id is a random
string kept in `sessionStorage` (`groundscribe:tab`), or in memory when the
browser refuses that. A duplicated tab copies `sessionStorage`, so an editor
that starts announces its tab id on a `BroadcastChannel`
(`groundscribe:tabs`); a live editor with the same id answers, and the
newcomer takes a new one. Without `BroadcastChannel` nothing is checked. A
tab therefore writes and clears only its own entry, and the editor only ever
reads the signed-in user's entries. Entries of version 1, which were kept per
article only (the key had no user or tab), are still read, as copies of an unknown tab.

**Copies from before a project held several articles.** Those entries were keyed by the
project's id. Migration 0014 gives each existing project one article with the same id, so
the key already names that article and nothing is renamed or moved: the editor of that
article finds the copy and offers it as it would any other. The keys
of the other things the browser remembers per article follow the same rule
([Routes and what the browser remembers](#routes-and-what-the-browser-remembers)).

**When it is written and cleared.** The entry is written 300 ms after the last
change while text is unsaved or a request is still in flight, because that
request may never arrive. It is also written at once when the page is hidden
or closed, when the editor is left, and when a save fails. After a save the
server accepts, the entry is removed only if it holds the document that was
just saved; text typed since stays. An editor that has been left writes and
clears nothing after its last write, so a request still in flight when the
writer opens the article again cannot touch the new editor's entry.

**Recovery.** When an article is opened, all of the user's entries for it are
considered. Entries equal to the opened document are deleted. Of the rest the
newest is the candidate:

- if its `baseEtag` is the opened etag, it is loaded into the editor as unsaved
  text, and a banner says so; the autosave then sends it;
- otherwise the article has changed since. The editor shows the article as it
  is, and a warning offers "Open my unsaved version", which puts the text in
  the editor, undoable, to be saved on top as a version of its own, or
  "Discard them".

An entry of this tab's that is not loaded is moved at once to a key of the form
`...:held-<random>`, which no tab writes to, so typing cannot replace a copy
the writer has not decided about. "Discard them" on loaded text goes back to
the article as it was opened: when nothing was saved since, that document is
shown again and nothing is sent; when the recovered text has been saved, that
revision is restored over it (a conflict is shown like any other).

**Several copies.** When more entries remain, the banner says how many older
unsaved versions the browser holds, and "Show them" opens a dialog with one row
each: when it was kept, how its text begins, its word count, "Open this
version" and "Delete". Opening a version keeps what the editor held as a copy
of its own and removes the entry it was read from once this tab's entry holds
it. Nothing else is deleted unless the writer chooses it. The Versions and
Export screens show a notice when the user has any entry for the article.

**Limits.** Entries are not removed on sign-out, so text survives a session
that ended, and they are readable by any script of the same origin in the same
browser profile; they are never sent anywhere. `localStorage` holds a few
megabytes per origin. When a write is refused, the user's entries for other
articles that are more than 30 days old are removed and the write is tried
once more; if the browser still refuses, the editor says under the save status
that it cannot keep a safety copy and that the tab should stay open until it
says Saved.

## Sources

A source is a file or pasted text that a writer supplies for the articles of a project, kept
in that project and shared by all of them. The original is stored unchanged, its text is read out by plain
code (no model is involved), and every passage of that text knows where it
came from, so that a later check can open the exact excerpt. [sources.md](sources.md)
is the description for users and for anyone adding a format.

**What is stored.**

| Table | Holds |
|---|---|
| `sources` | One per file: its project, name, `origin` (where the original lives, when a program said so), media type, role (`source`, or `draft` for an existing draft that is never used as evidence), and its current revision |
| `source_revisions` | One per version of the file: ordinal from 1, the file name it arrived with, the original's snapshot, size and SHA-256, status (`processing`, `ready`, `unreadable`, `failed`), a sentence of detail, the kind of locator, counts, the snapshot of the extracted text, and `origin_revision`, `origin_author` and `origin_recorded_at` where a program said them |
| `source_segments` | One per passage: ordinal from 0, kind, text, its hash, offsets into the revision's text, and the locator |

A source belongs to its project and is reached only through it, so a project
that is not the caller's, or a source that is not in that project, is "no such
project" or "no such source" (404). Every article of the project may draw on every
one of its sources, and none is expected to use them all. Deleting a source or a project deletes the
revisions and segments with it, and the rows of their snapshots; the bytes are
content-addressed and stay until `groundscribe storage prune`.

**Revisions.** Replacing a file adds a revision, numbered from 1, and makes it
the current one. Earlier revisions stay, with their text, segments and
original. `GET .../revisions/{ordinal}/changes` compares a revision with the
one before it by the hash of each segment's text (`difflib.SequenceMatcher`
over the two sequences) and says which segments are new and how many went. A
later check can use that to tell which of its assessments rest on text that
moved.

**Segments and locators.** An extractor returns the whole text of the file as
Python text and a list of segments, each with `char_start` and `char_end`
(Python string indexes, end excluded) such that
`text[char_start:char_end] == segment.text`. The locator is what a person is
told:

| Locator kind | Locator |
|---|---|
| `line` | `{"line_start", "line_end"}`, counted from 1, inclusive |
| `page` | `{"page", "paragraph"}`, counted from 1 |
| `paragraph` | `{"paragraph"}`, counted from 1 |
| `row` | `{"row", "columns"}`; the header is row 0 and the first data row is row 1 |

The extracted text is itself stored as a snapshot, so a draft can be opened
in the editor from it and a segment can be shown in its surroundings.

**Adding a file.** `POST /projects/{id}/sources` reads the upload in pieces and
stops as soon as it passes 25 MB. In one transaction it stores the bytes,
records the source and a revision that is `processing`, and enqueues an
`extract_source` job; the response names that job (`job_id`) so the web app can
follow its events. Pasted text takes the same path, stored as a Markdown file.
A name is only ever shown; it never builds a path. The same holds for `origin`:
it is text that is kept and shown, never opened or fetched. A program adds
sources through the same `SourceLibrary` calls, with the origin fields given
([below](#importing-sources-from-a-program)).

**The extraction job** (`sources.extraction_job`) reads the original in one
short transaction, runs the reader in a thread, **with no transaction open**,
and writes the segments and the outcome in another. It emits `source.extracting`
and then `source.extracted` with `{"status"}`. A file that cannot be read is not
a failed job: its revision becomes `unreadable` with a sentence saying why, or
`failed` if the reader itself broke (the exception is logged, never the file's
content), and the job completes. A revision that is gone by the time the text is
ready, because its source was deleted, is dropped without a trace. A job gets
three attempts, so a database that was busy once does not strand a revision.
`POST .../retry` reads a revision that is `unreadable` or `failed` again, and
one that says `processing` though its job is gone or has ended.
A job that fails on every attempt, or whose worker vanished on the last one,
would leave its revision `processing` for ever; a kind can register a failure
hook with the worker, and the hook for this kind marks the revision `failed`
("The file could not be processed. Try again.") and clears its `job_id`. The
hook runs in a transaction of its own after the job is failed; if it breaks,
that is logged and the retry rule above still lets the person read the file
again.

**Limits** (`sources.limits`): 25 MB per file, 2,000,000 pasted characters,
200 sources per project, 5,000,000 characters of extracted text (the text is
cut between two segments and the revision says so), 20,000 table rows, 2,000
PDF pages, 50,000 passages per revision (more makes the file unreadable), 120
seconds to read a file, and for a Word file 100 MB unpacked and a compression ratio
of 200. A reader cannot be stopped from outside its thread, so each takes a
`Deadline` and checks it between pages, rows, paragraphs and blocks; time up
makes the file unreadable ("The file took too long to read."). Fenced blocks are
paired with their closing line in one pass, so reading a file takes time in
proportion to its length.

**Tables** (`sources.tables`, `sources.pipe_tables`, `sources.table_links`) are read
from the extracted text of a revision on request and stored nowhere: a CSV or TSV
file is one table and each pipe table of a Markdown source is one, with column
names made distinct and rows numbered as the segments of a file are
([sources.md](sources.md#tables-in-sources)). `TableLinks` is bound to a session and
reads the saved article's tables that have an `origin`, the revision each was copied from
and the newest revision that was read, all of which are kept, and says which cells
changed by hand or in the source; it needs no table or migration of its own, because
revisions are never deleted before their source ([tables.md](tables.md#the-link)).

**Search** (`sources.search`) ranks the passages of a project's sources for a
query with BM25 over lower-cased words (`\w+`, numbers included). It is written
here rather than left to the database so that SQLite and PostgreSQL answer
alike. It reads the current revision, once read, of each source whose role is
`source`: a draft, a revision still being read and an unreadable one are not
searched. `Bm25Index` counts the words of the passages once and ranks any number
of queries against them; a check builds one index for all its claims, and `rank`
is the same thing for a single query.

## Importing sources from a program

`importing` and `mcp_server` let a program, such as a writer's coding assistant,
add a pack of sources to a project. [mcp.md](mcp.md) describes the tools and the
upload endpoint for users. Nothing in either calls a model, reads a source's text
or touches the article.

**Two steps.** `preview_source_import` judges each item of a batch and
`commit_source_import` imports what was previewed. Between them the batch is
**staged**, so that a commit imports the previewed bytes and not anything sent
again, and so that the program does not have to resend a large batch.

- **The preview** (`importing.previews`) judges each item on its own (title, text
  or upload, a format that is read, size, origin fields) and then against the
  project (`importing.catalogue`): its origin, or without one its title among the
  sources that have none, finds the source it is the same as, and the SHA-256 of
  the bytes, computed by the server, says whether it differs. Only sources that
  are evidence are matched, never an existing draft (which still counts towards
  the 200). An item with an origin that matches none may be the source that has
  no origin and holds the same bytes, which a commit then records the origin on;
  a commit also records a newer revision, author or time on the current revision
  of an unchanged source (`SourceLibrary.record_origin`), without a new revision.
  The outcome is `add`, `update`, `unchanged` or `rejected` with a sentence. A rejected item
  does not fail the call. Nothing is added to the project.
- **The commit** (`importing.commits`) takes the project's source lock, judges
  every item again against the project as it is now, and adds or replaces through
  `SourceLibrary` (so the 200-source limit, the `extract_source` job and the
  claims that rest on a changed source behave as in the web app). An item the
  library refuses is `failed` with its sentence, undone by a savepoint, and the
  others go on. The result is stored on the batch, so committing again returns it
  and adds nothing; the batch's bytes are released at the commit.
- **Staging** (`importing.staging`) keeps two kinds of row, `staged_uploads` (a
  file sent to `POST /mcp/uploads`, 24 hours) and `staged_imports` (a previewed
  batch, one hour). Their bytes are ordinary snapshots in the content store, of
  type `staged_import`, which is what keeps `storage prune` from collecting
  them: a blob that a snapshot names is never unreferenced. A batch that names an
  upload gets a snapshot row of its own over the same blob
  (`SnapshotStore.share`), so each expires on its own. The rows are deleted when
  their time is past, **by whoever next stages something** (nothing runs
  periodically), and with their user or project by the cascade; deleting a
  project also deletes the snapshots of the batches staged for it. One user may
  have 200 MB staged, counted under a `db.serialise` lock, and 20 previews
  waiting: staging a new one removes the oldest. Expired rows are removed by
  statements on their ids, so two requests purging at once do not trip over each
  other.

**The endpoint.** `mcp_server.server.McpEndpoint` builds the SDK's `MCPServer`
once for each application: stateless, plain JSON answers, no sessions. Its ASGI
app is a *route* of the API (`POST /mcp`), not a mount, so the bare path is
answered and not redirected to a path with a slash; `create_site` routes `/mcp`
and `/mcp/*` to the API unchanged, which is why they are at the root of the
server and not under `/api` (`/api/mcp` is routed to a 404, so there is one
address). The SDK's session manager runs the tools' tasks and
can be run once, so the application's lifespan runs it, and the site runs the
API's lifespan, because a lifespan of an application that is mounted or routed
to is not run by the one that does. An application built without one runs no
tool (the call fails), and each test builds its own application. The SDK's own
check of the `Host` and `Origin` headers, which by default accepts only
`localhost`, is switched off, since an installation has any host name and the
attack that check stops needs a credential the browser sends by itself (see
[mcp.md](mcp.md#security)). The SDK configures the root logger when a server is
built; the application guards against that, as it formats only its own records.

**Who is calling.** The guard (see *The access check* below) leaves the key's
identity on the request as `access_key`, never as `identity`; a tool reads it
from the request the SDK hands it (`mcp_server.access.caller`) and does its
database work in the thread pool through the runtime's transactions, as a route
does. A tool that finds no identity refuses. An `AccountError` becomes a tool
error with the same sentence a route would answer with, and a project that is
not the caller's is "No project with that id. Call list_projects.".

## Claims

A claim is a mark in the document that carries only an id; its state, linked
passages and history are rows in `claims`, `claim_evidence` and `claim_events`.
[claims.md](claims.md) describes them for writers and contributors. Three
connections matter here.

- **Saving.** `DocumentSaver` is given a `reconcile` callable and calls it with
  the new head document in the same transaction, under the article lock the
  save already holds. The routes that save, restore and create an article or a project pass
  `api.document_reconciler.document_reconciler`, which tells `claims.sync` and
  `comments.sync` in turn; `projects.saving` knows nothing about either.
  It runs only when a document was stored, so a save refused for a conflict
  reconciles nothing. It reads the article's claims once and takes a bounded
  number of queries however many there are.
- **Sources.** `sources` defines a `SourceWatcher` and does not import
  `claims`. The extraction job and `SourceLibrary` are given a watcher, which
  is told when a revision's text was read or found to be missing, before a
  source is deleted, and when its role becomes `draft`.
  `claims.staleness.EvidenceWatcher` is the one implementation. The served
  application passes it in `app.bootstrap` and `api.source_access`. A change to a
  source reaches the claims of every article that has one resting on it, each article
  locked as a save locks it, in the order of their ids.
- **Changes by the writer** (linking, unlinking, resolving, reopening) take the
  article's row lock before they read the claim, so they cannot interleave
  with a save. A claim id is the id of its mark in the document and is unique across
  articles: a mark of a claim that belongs to another article is not this article's.

Nothing in the package calls a model or enqueues a job. The checking job
(`checking`, below) records its results through `ClaimLedger.record_check`,
which is guarded by the hash of the words that were checked.

### Checking

`checking` is the one place claims and a model meet. `POST .../claims/check`
refuses without a saved connection and enqueues a `check_claims` job with the
key `check:<article_id>` and `supersede=True`: a waiting check is replaced by
the newer request, and one already running is returned as it is. The handler
(`checking.job`) only orchestrates. It reads the article, its claims, their
links, the sources' passages and the owner's saved connection in one short
read transaction (`snapshot`). Only after it has closed is the client built from
the connection (`SavedConnection.prepare`), which under the `public` endpoint
setting resolves the host name; and no transaction is open while a model is
called. Detection (`detection`) and judging (`verdicts`) call the model
through `StructuredGenerator` under one provenance operation; retrieval
(`retrieval`) ranks passages with one `sources.search.Bm25Index` and calls
nothing. Which claims a check of scope `open` judges is a pure function of facts the
snapshot holds (`CheckRequest.judges`): a claim that was settled and has not
changed is left alone. An article with no source text still gets its assertions
found, as unchecked claims, by a check of scope `all`; a table's cells are not scanned, since
they hold values and not sentences. Results are written one group at a time (`apply`), each in its own transaction
under the article lock and each guarded by the hash of the words it judged and by
the links the claim had, so a check that fails or is cancelled keeps what it had
written, and a result for text or links that changed meanwhile is discarded and
counted. Asking for a check takes the article's row lock first, so two requests at
once are handed one job. The check's provenance operation is closed in a `finally`,
cancellation included. No transaction is held
across a model call, and a model failure fails the job with a sentence for the
writer. Check status for the web app is read from the article's `check_claims`
jobs, so no table was added.

### Drafting

`drafting` is the second place a model is called. `POST .../draft` refuses without
a saved connection, refuses a request that says nothing and has no source text
(422) or names a source that is not the project's (422), answers the live draft
if there is one (key `draft:<article_id>`, no supersede) and otherwise enqueues a
`draft_article` job, at most five a minute per article. The handler
(`drafting.job`) reads the project's ready source passages, which are all the article's to draw on (and those of its
draft-role sources, for a voice sample) and the owner's prepared model in one
short transaction (`snapshot`), chooses the text to send without a model
(`material`, which asks `sources.selection` and so ranks with `sources.search.rank`
when it does not all fit), opens
one provenance operation of kind `draft_article` and streams the answer
(`writer`, through `PreparedModel.stream_text`, which is
`StructuredGenerator.generate_text(on_text=...)` under the job's own output budget) with no
transaction open. The text becomes `draft.delta` events in pieces (`jobs.pacing`), and
`draft.done` carries the cleaned Markdown. The job's result is that event's
payload: nothing is written to the article, a revision or a claim, because
turning Markdown into the editor's content is done by the web app. The last
draft for the web app is read from the article's `draft_article` jobs, so no
table was added. A cancelled job stops reading the stream at its next piece.

## Comments and edits

A comment is a `comment` mark in the document that carries only an id, and a row
in `comments` keyed by the article and that id. The web app makes both. The
words, the status and the error live in the row; the document never holds a
status. [comments.md](comments.md) describes them for writers and contributors.
Three connections matter here.

- **Saving.** `comments.sync.reconcile` runs where claims are reconciled, in the
  same transaction under the same lock: a comment whose mark is gone gets
  `detached_at`, and one whose mark is back has it cleared. It reads the
  article's comments once and creates nothing.
- **The routes** (`api.routes.comments`) take the article's row lock before they
  change a comment, so a change cannot interleave with a save. Changing a
  comment's words, removing one, and every decision about a proposal go through
  `comments.ledger` and `comments.proposals`, which keep one rule: a comment's
  status follows its in-scope proposals only. `comments.decisions` is the table
  of allowed decisions, applied in order in the request's transaction, so one that
  is refused rolls back those before it.
- **Proposals** are rows (`edit_proposals`, linked to comments through
  `edit_proposal_comments`) holding Markdown and a target. Nothing here, and
  nothing in the job, changes the article, a revision or a claim.

A comment has a `scope`. A `selection` comment is what is described above. An
`article` comment is a note on the whole article: it has no mark and no quote, so
`comments.sync.reconcile` leaves it alone and no save can detach it, and the edit
run never takes it (`editing.request.choose_comments`). It is answered by the
revision of the whole article, below.

### Editing

`POST .../comments/fix` takes the article's row lock, chooses the comments
(`editing.request.choose_comments`), refuses without a saved connection, and
enqueues a `propose_edits` job with the key `edits:<article_id>`; a run waiting
or running is refused rather than replaced, and at most six requests a minute
are taken. The handler (`editing.job`) only orchestrates. In one read
transaction it reads what a check reads (`editing.snapshot` calls
`checking.snapshot.take_snapshot`: the head revision's document, the claims with
their linked passages, the sources' passages and the saved connection) and the
comments that are still waiting. The client is built after that transaction has
ended (`SavedConnection.prepare`), as a check does.

Everything up to the model call is a pure function. `scopes` finds each comment's
scope with `document.extract_pieces` and groups the comments whose scopes
intersect. `material` renders the passage, the article around it and the source
passages within the budgets. Each group is one call through
`StructuredGenerator` under one provenance operation (`proposer`), with a schema
that holds the replacement of a passage inside one block to inline Markdown, so
that an answer that is not goes up the repair ladder: inline Markdown for a passage
inside one block, raw text for one inside a code block, and one Markdown block for
each of the blocks that are not adjacent siblings (list items, a paragraph and a
list), which `document.sibling_runs` tells apart. A table is shown in the article around a
passage as a pipe table, whole, and is never a passage: `material` refuses a scope
that has a cell among its blocks (the comment is told so, and the model is not called),
`verify` never takes a quote found in a cell for a suggestion, and `apply` stores a
proposal out of date when its passage has moved into a table meanwhile. `verify` then decides what is
kept. An answer the model cannot be held to (not JSON, not the schema, cut
off, declined) fails its group alone; any other `GenerationFailed` is the
endpoint's and stops the run. `apply` stores each group in its own transaction
under the article's lock, and only if the comments are as they were read and the
text is still there: it finds the passage again from the comments' marks in the
head document, so text added earlier in the block moves the edit instead of
spoiling it, and stores the offsets it finds. Otherwise the proposal is stored out
of date, or the group is skipped. Whatever breaks anywhere in the run, the writer
is told one sentence (`jobs.stopped`, `api.job_failures`), the same in the run's
state and in the job's events; the log keeps the exception. The provenance operation is closed in a `finally`, cancellation
included, as a check's is. No transaction is held across a model call.

The last run for the web app is read from the article's `propose_edits` jobs,
so the run needed no table of its own.

### Revising

`POST .../revision` is the third place a model is called, and the one whose answer
is the whole article. It takes the article's row lock
(`revising.request.choose_notes`), refuses while a revision, a draft or a run of
edits is waiting or running, discards the revision that was finished and not
decided (its notes wait again), chooses the notes, refuses an article without
text and a missing connection, and enqueues a `revise_article` job with the key
`revision:<article_id>`, at most five a minute per article. The handler
(`revising.job`) follows the draft's shape: one read transaction (`snapshot`: the
head revision's document, the waiting notes, the sources' passages, the saved
connection), the material without a model (`material`: the article as Markdown by
`document.markdown.document_markdown`, which agrees with the web app's exporter,
and the sources by `sources.selection`), one provenance operation of kind
`revise_article` around one streamed call with no transaction open (`writer`),
and a second short transaction to record the answer (`apply`).

The answer is plain text: the article, a line holding only `===NOTE===`, and the
model's note. `writer.ArticleStream` passes the article part on as `revision.delta`
events and holds back the line that might be the marker; `split_answer` splits the
whole answer. `verify` refuses an answer with no article or one that says what the
article says, and lists the figures neither the article, the notes nor the sources
shown state (the prose reading of `editing.verify`). A table in the article is shown as a
pipe table and `verify` refuses an answer whose pipe tables (header and rows, not spacing or
alignment) are not the article's, since the writer's table may be linked to a source. `apply` records the result
under the article's lock, and only if every note is still waiting with the words
the run read and the job is still running; otherwise the run fails whole, since the
writer takes a revision entirely or not at all.

A finished revision is the job's result, so the article's text is stored once and
no table was added. It is *waiting* until a decision is added to that result
(`revising.waiting`): `POST .../revision/decision` makes the notes `applied` or
`pending`, and so does anything that makes the revision stale (rewording or
deleting a note it answers, a new run, `comments.ledger` calling
`WaitingRevisions`). Cancelling a run, or starting one, also makes `pending` any note
a run marked `proposed` and nothing waiting answers, which is how a run that was
stopped between recording and finishing leaves nothing behind.

### Reviewing

`POST .../review` is the fourth place a model is called, and the one whose answer is
a judgement of the article, not text for it. It refuses an article without text and a
missing connection, then takes the article's row lock (`reviewing.request`), refuses
while a review is waiting or running and while a draft, a revision or a run of edits
is, applies the writer's line (a given one is kept on the article, `articles.review_brief`;
an empty one clears it), and enqueues a `review_article` job with the key
`review:<article_id>`, at most five a minute per article. The handler
(`reviewing.job`) has the check's shape rather than the draft's, since its answer is
structured and short: one read transaction (`snapshot`: the head revision's document, the earlier rounds
of the article (`rounds`: the newest three, each note with what became of it, in words,
unless the writer started over) and the saved connection), the material without a model
(`material`: the article as Markdown, the earlier rounds and the writer's line; neither the sources nor what the claim check found are read, because
the editor judges the writing and whether the facts hold is the check's business), one provenance operation of kind `review_article`
around one structured call with no transaction open (`editor`, through the same
generator and repair ladder as the other structured calls), and a second short
transaction to record the answer (`apply`).

The schema the model must satisfy checks that the verdict agrees with the weights (`ready`
when no note is a `must`), and, once the notes the writer already decided against are
left out (`repeats`), that it still does; a disagreement goes through the repair ladder
like any answer that does not fit. `verify` decides what is kept of the answer: at most 30 notes, each about a passage that
`locating` found in one block of the saved document (exactly, then with whitespace,
quotation marks and Markdown emphasis marks read alike, taking the first place) or else a
note on the whole article that says which passage it was about. `apply` records it under
the article's lock and only while the job is still running, numbering the review after the
article's last round and deleting the rounds beyond the newest ten (all of them, when the
writer started over, which makes it round 1), so that a review that was cancelled, or that
failed, changes nothing. The review and its notes are two tables, `reviews` and `review_notes`;
a note's `target` is the JSON of an edit proposal's range target. Deciding a note
(`reviewing.ledger`, `POST .../review/notes/{note_id}/decision`) records `accepted`,
`discarded` or `reopened` (for the notes of the latest round only) and the id of the comment an accepted note became, which the
web app made first through the comment routes; it changes no comment and no document.

## Jobs

Slow work runs in the worker, not in a request.

- **Queue.** A job has a `kind`, a JSON payload, an owner and a status. Jobs
  with the same `dedupe_key` collapse into one active job; `supersede` replaces
  a pending one with newer input.
- **One job at a time for an article.** The keys of the jobs that work on an article
  name the article (`check:<article_id>`, `draft:<article_id>`, `edits:<article_id>`,
  `revision:<article_id>`, `review:<article_id>`), and so do their rate limits (five or six
  requests a minute for each kind and article). A draft, a run of edits, a revision and a
  review of one article keep each other out as the pages of each say, and never the jobs of
  another article: two articles of one project can have a draft and a review running at the
  same time, each with the writer's saved connection. Reading a source is the project's
  work (`dedupe_key` `extract:<revision id>`) and takes no part. Deleting an article cancels
  what it has waiting or running first.
- **Claiming.** A worker claims a job with a conditional update, so two workers
  never run the same job. A running job renews a heartbeat; a job whose
  heartbeat stops is reclaimed after its lease expires.
- **Handlers** are `async` functions registered by kind. A handler gets a
  `JobContext` with `transaction()` for short units of database work,
  `emit()` for progress events and `cancelled()`. It reads its inputs in one
  transaction, makes the model call with **no transaction open**, and writes
  the result in another. Editing therefore never waits on a model. A kind may
  also register a failure hook, which runs once a job of that kind has failed
  for good (its last attempt failed, or its worker vanished on it), in a
  transaction of its own; one that raises is logged and changes nothing.
- **Concurrency.** A worker runs up to `GROUNDSCRIBE_WORKER_JOBS` jobs at once
  (default 4), as that many slots of one loop, each claiming a job, running it and
  claiming the next, so one long check does not hold up another user's source
  reading. A job's claim, heartbeat, cancellation and release on shutdown belong to
  that job alone. The first stop lets every job in hand finish; the second hands
  each back to the queue. `groundscribe worker run` and the server's own worker run
  the same code. No handler awaits inside a transaction, and a test reads the source
  to keep it so.
- **Events.** Progress is appended to `job_events` and streamed to the browser
  as server-sent events from `GET /jobs/{id}/events`, to the job's owner only.
  A stream is one long response, so it re-checks every few seconds that the
  session it was opened with still stands, and ends when it does not.
- **Threads.** The worker's database work is synchronous and can wait on a
  lock for as long as the busy timeout. Inside `serve` the worker therefore
  runs on an event loop of its own in a thread of its own
  (`jobs.worker.WorkerThread`), so a handler, or a claim that is waiting for a
  lock, never stops the server answering requests. The event stream, which
  does live on the server's loop, makes each of its reads in a worker thread.

## Models

`llm.protocol.LLMClient` is the one interface every model client implements:
`complete` and `stream` over a provider-neutral request and response. A client
is constructed from explicit arguments only (base URL, optional key, model);
nothing is read from the environment, including proxy variables, and no client
has a default address. `llm.factory.build_client` builds one from an API type
and what the user entered. [models.md](models.md) is the full description.

Clients by API dialect:

| API type | Client |
|---|---|
| `openai_compatible`: Chat Completions | `llm.adapters.openai.OpenAIClient` |
| `anthropic`: Messages API | `llm.adapters.anthropic.AnthropicClient` |
| `ollama`: native API | `llm.adapters.ollama.OllamaClient` |

All three share `llm.endpoint`: the base URL and key are validated, redirects
are never followed, waits are bounded, and whatever an endpoint sends back is
truncated and has the key removed before it can enter an error message. The
installation decides where a connection may point (`GROUNDSCRIBE_MODEL_ENDPOINTS`,
see [models.md](models.md#where-an-endpoint-may-be)); the client factory
enforces it.
Listing models is optional and lives in its own protocol
(`llm.capabilities.ModelLister`).

`llm.connection_test.test_connection` probes a client with at most ten small
model calls and reports, per capability, whether drafting, structured output,
streaming and the model list work. It stores nothing itself; given a
`ProbeTrace` (which `connections.testing` always hands it) it records each model
call under an operation of kind `test_connection`, so its calls are traced like
every other.

`llm.generation.StructuredGenerator` turns a prompt template plus a Pydantic
schema into a validated object. It supports three structured-output modes,
because endpoints differ in what they honour: a native JSON schema, JSON mode,
and *prompted* (the schema is written into the prompt and the reply is
parsed). An invalid reply goes through a short repair ladder: retry with the
rejected answer and its validation errors, then a constrained repair prompt,
then failure. A refusal, a truncated reply, an empty reply or a refused
request (400, 401, 403, 404, 422) is never retried. A failed connection, a
rate limit or a server error is retried with a doubling wait, and a read
timeout at most once.

`llm.fake.FakeLLMClient` is a scripted client for tests; the test suite never
calls a real model.

`connections` holds what a user saved: one `model_connections` row per user,
with the key encrypted by `privacy.SecretBox`, and `connection_tests`, the
last hour's test results. `connections.settings_form` checks the form with the
model layer's own rules; `connections.testing` runs `test_connection` for a
user with no database transaction open while the endpoint is called, limited
to six tests a minute and one at a time; `connections.store` attaches a test
result to saved settings only when their fingerprint (API type, base URL,
model, a digest of the key) matches, so changed settings clear earlier
findings. `connections.targets` turns the stored connection into a `ModelTarget` and
a generator whose recorder redacts the key, in two steps: `read_connection` reads it
(and decrypts its key) in the caller's transaction, and `SavedConnection.prepare`
builds the client, which can resolve a host name and so belongs after the
transaction has closed. `prepare_model` does both for a caller that does not mind.
It is the entry point every feature that calls a model uses: claim checking,
drafting, proposing edits, revising and reviewing do. Saving never contacts the
endpoint.

## Provenance

Every piece of model-assisted work is an `operation` (who, which project and article, which
job, what kind, outcome). Each attempt at a model call is a `model_invocation`
linked to it, with the template id and version, the model, token usage, and
snapshots of the exact request and response. Requests and responses pass through a
redactor first, so keys and bearer tokens are never stored.

**Every call is recorded.** The one path to a model is `StructuredGenerator`, which
records each attempt, failed ones and retries included, through the
`ProvenanceRecorder`; the connection test is the only other code that asks a client for
an answer, and records its calls the same way. A test (`test_traces_audit`) runs each
kind of job that calls a model and fails when a job kind is added that is not decided
one way or the other, or when another module asks a client for an answer. A job is
linked to its operations by `operations.job_id`, written where the operation is
started (a plain string, as the other tables name a job; operations that predate it
have none). A job that calls a model makes one operation each time it runs.

**Reading them** is `provenance.traces`: a `Traces` object bound to a session, the blob
store and a `TraceScope` (a user, and optionally a project; the list may also be kept to one job or one article). Every query is limited to the
scope's user, so an operation of somebody else, or one with no user, is not found; the routes
(`api.routes.traces`) differ only in the scope they build, for a project and for the user's
Settings. A page of operations is read in one query and its calls counted and summed in a
second, grouped in the database. The page's `before` cursor is the start time and id of the
last row, encoded; ordering is by start time and id, newest first. A payload is read through
`SnapshotStore` and returned as the JSON that was stored, cut at 2 MB with a flag.

**Deleting them** (`provenance.removal`) is the only way they go. It removes the
operations, their invocations and the snapshot rows of their requests and responses,
after clearing `revisions.operation_id` (the one foreign key that names an operation) of
the operations it removes, and keeps an operation that is still marked as running unless it is stale (no call
recorded, and not started, for `provenance.removal.STALE_AFTER`: a model client's timeout twice
and the longest backoff, more than a call or a connection test can be silent). The
blobs are left, as when a project is deleted, for `groundscribe storage prune`.

## Accounts and access

`accounts` holds five tables and the rules around them. Details for operators
are in [accounts.md](accounts.md).

| Table | Holds |
|---|---|
| `users` | Sign-in name (lowercased, unique), name, argon2id password hash, role, when disabled |
| `sessions` | SHA-256 of the session token, when opened, last used, absolute end, when revoked |
| `access_keys` | SHA-256 of a key, its first characters, its name, when made and last used (at most once a minute); revoking deletes the row |
| `setup_tokens` | SHA-256 of a one-time link token, its purpose, expiry, when used |
| `sign_in_attempts` | Keyed digest of the name as typed (people type their password there), client address, outcome, time; what throttling counts |

No table holds a password, a token or a key, only hashes.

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
application's own: scheme, host and port. This applies to public paths too.

**Access keys.** Paths under `/mcp` are neither public nor checked for a session:
the guard hands them to the key check (`api.key_access.require_access_key`),
which reads `Authorization: Bearer`, looks the hash up (a key of a disabled
account is refused, as a session is) and answers 401 with `WWW-Authenticate:
Bearer` otherwise. The two checks never mix: a key is not looked at on any other
path, and a cookie is not looked at on these. No CSRF check applies to them and
no CSRF cookie is set, because nothing there is read from a cookie.

**Flows that hash a password own their transactions.** Hashing is slow on
purpose, so sign-in, first-run setup, link redemption and password change read
what they need, hash with no transaction open, and then write. Sign-in and
password change also count the attempt in a transaction of its own *before*
the password is checked, so guesses sent at the same moment cannot all slip
under the limit, and so the count survives the refusal.

**The ownership rule.** Every table that holds a user's material has a
`user_id` foreign key to `users`. A request loads such a row only through
`accounts.ownership.load_owned`, which raises `NotFound` both when the row does
not exist and when it belongs to someone else. The API answers 404 in both
cases, never 403, so an identifier cannot be probed. Jobs and projects are
under the rule, and a project's sources and its articles are reached only through
their project, and an article's revisions, claims, comments and reviews only through the
article, found in the project it is asked for in (an article of another project of the same
user, asked for under the wrong project, is as much "not found" as another user's). A model connection is addressed by no identifier at all: its
routes read and write the signed-in user's own row, so there is nothing to
change. Later tables follow the same pattern. The administrator role is
not an exception: no admin route returns anything but account records.

Two tests keep this honest as routes are added. One walks every route and
fails if a route with a path parameter is neither in the cross-user harness
(`backend/tests/ownership_harness.py`) nor exempted there with a reason. The
other calls every operation in the API contract without a session and expects
401 from all but the public list.

## What is kept secret, and how it is checked

Ten things are secret. Each is kept in one form in one place, and each has a
short list of places it may be seen.

| Secret | Typed or made | Kept as | May appear only in | Guarded by |
|---|---|---|---|---|
| The writer's model API key | The connection form | `model_connections.api_key_encrypted`, encrypted with `keys/secrets.key`; in memory in a `SavedConnection`, whose `repr` hides it | The one request header that carries it to the endpoint (`Authorization` or `x-api-key`) | `has_api_key` is all a response says; the generator's redactor holds the key, so provenance never stores it; `llm.endpoint.scrub` removes it from whatever an endpoint says, as written, JSON-escaped, URL-encoded and in base64, before that enters an error |
| Account passwords | Setup, sign-in, link redemption, password change | argon2id hash in `users.password_hash` | Nowhere. The request that carries one is not echoed: a refused body is answered without its input | No log line, response field or exception carries one |
| What was typed as a sign-in name | The sign-in form | A keyed digest (`SecretBox.digest`) in `sign_in_attempts.login` | Nowhere. The name is not logged either | People type their password into the name field, so the name is treated as one |
| Session tokens | Made at sign-in | SHA-256 in `sessions.token_hash` | The `groundscribe_session` cookie of the response that opens the session | `HttpOnly`; never in a body |
| Access keys | Made in Settings | SHA-256 in `access_keys.token_hash`; the first eight characters in `prefix` | The response to `POST /settings/access-keys`, and the `Authorization` header of the program's requests | A list shows `prefix` only; the access log records no header; no log, event, provenance record or other response has one (a test reads them all after a run that uses keys) |
| CSRF tokens | Made on first contact | Not stored | The `groundscribe_csrf` cookie, which the page repeats in a header | Double submit only |
| Setup and reset link tokens | Made by an administrator, or by `users reset` | SHA-256 in `setup_tokens.token_hash` | The response that issues it (`POST /admin/users`, `POST /admin/users/{id}/reset`) and the line `users reset` prints | `/setup/<token>` is replaced in the access log |
| The server's encryption keys | Generated on first use, or supplied in the environment | `keys/*.key`, 0600 in a 0700 directory, made with those modes whatever the umask; a key from the environment is never written to disk | Its file | Not in the database, a blob, a log, a response or a traceback (`pretty_exceptions_show_locals` is off) |
| The database password | `GROUNDSCRIBE_DATABASE_URL`, or `GROUNDSCRIBE_DATABASE_PASSWORD` | The environment | `bootstrap.database_url()` and the engine built from it | An engine and a URL print it as `***`; a failed statement does not quote its values: SQLAlchemy's text hides the parameters (`hide_parameters`) and `db._without_row_values` cuts the server's own message down to its primary line (see Logs) |
| Credentials in an endpoint address | Typed in the base URL | Never kept: `validate_base_url` refuses the address | An address that an endpoint redirects to is shown without its user name and password | `endpoint.without_userinfo` |

Where each could be seen, and what stands in the way:

| Place | What keeps a secret out |
|---|---|
| Response bodies | Response models have no field for one (a test walks the contract); a refused body is answered without its input; an unhandled error is the fixed text "Internal Server Error" |
| Response headers | Only the two cookies above; every response carries `no-store` |
| The OpenAPI document and the interactive docs | The application serves neither (`/docs`, `/redoc`, `/openapi.json` are 401 signed out and 404 signed in); the contract is the file `contracts/openapi.json`, which holds no value that looks like a credential |
| Job payloads, results, events and the error a job keeps | A job's payload is the request, never a key; a job of a kind a writer waits for ends in a sentence for the writer (`jobs.stopped`, `api.job_failures`), and the raw error stays in the log |
| Error sentences shown to the writer | What an endpoint said is cut to 300 characters and scrubbed of the key and of any address's credentials; its headers are never shown |
| Provenance records and stored prompts and answers | `provenance.redaction.Redactor`, holding the connection's key as well as the shapes of credentials, runs before anything is written |
| Logs | `observability.logging` redacts the event, its fields and the traceback before `logging` sees the record, and an exception is logged as text; the access log hides link tokens; the engine does not quote the values of a failed statement: PostgreSQL's message carries the row (`DETAIL:  Key (login)=(...) already exists.`, `Failing row contains (...)`, or the value it could not read), so an event on every engine, `db._without_row_values`, keeps only the primary message, the error class, the SQLSTATE and the constraint name, on the driver's error as well as on SQLAlchemy's, because a traceback prints both. `is_unique_violation` and the API's contention check read what is kept |
| What the command line prints | `users reset` prints the link it exists to print and nothing else secret; a crash prints no local variables |
| What is sent to the model | Only what [models.md](models.md), [claims.md](claims.md), [drafting.md](drafting.md) and [comments.md](comments.md) say: no account name, no id, nothing of another project, another user or another article |
| Files under the data directory | A data directory the application makes is 0700; the database is made 0600 (and SQLite gives its `-wal` and `-shm` the same); blob files are 0600; keys as above |

**How it is checked.** `backend/tests/secret_scan.py` plants one value for each
kind of secret (a model key, a password, the user name and password of an
address, a database password), runs a feature end to end, and reads every
place a secret could have gone: every log record at every level, the libraries'
included, as received, as our formatter writes it and as a plain handler would;
every response's body and headers; every row of every table; every stored blob;
every job event; what a command printed. What the run itself made (session,
CSRF and link tokens, password and token hashes, the server's key files) is
harvested and looked for the same way. Each is looked for as written, URL-encoded,
JSON-escaped, in base64 (both alphabets), as hex, lower-cased and with `Bearer` in
front. The code never shows part of a key, so the first and the last eight
characters of a key are looked for as well. A secret is allowed in its
*homes*, which are named: a hash in its own column, a link token in the response
that issues it, a session or CSRF token in the cookie made for it.

Access keys are in the sweep: the key is a secret that may be only in the response that made it, and
its hash only in its own column (`test_secret_access_keys.py`). The scenarios are in `test_secret_flows.py` (the connection form, a check, a draft
that streams and one that is cancelled, comments fixed by the model, each against an
endpoint that fails in every way, and quotes the request it refused, key included),
`test_secret_accounts.py` (a whole account lifecycle), `test_secret_cli.py`,
`test_secret_exceptions.py` (a unique, not-null, foreign-key and check violation, each with a planted value in the row, on whichever database the suite runs on), `test_public_surface.py` and
`test_data_directory_permissions.py`. `test_model_requests.py` reads what each
feature sends. `test_secret_scanner.py` plants a secret in every kind of place and
proves the scan finds it, in each form: a scan that cannot fail proves nothing.

**What is not promised.**

- A model's own answer is the model's. The key is not in any prompt, but an
  endpoint that put it in an answer (a proxy that shows its request as the
  completion) would have it kept where the answer is kept: in claim reasons, in
  a proposal's note, in a draft and so in the job's events. Provenance still
  stores the answer with the key removed.
- The redactor knows the shapes of credentials and the key it is told. A secret
  with no shape that reaches an exception message is not recognised, which is
  why the code keeps them out of messages rather than relying on it.
- An unhandled error in a request is logged by the server's own logger, not
  ours, and so is not redacted. What it can hold is limited by the rest of this
  section.

## API

`api.app.create_app` builds the application. Routes get a database session
through `SessionDep`, which commits when the handler returns and rolls back if
it raises. Every path outside the public list passes through the access check,
so a route added later is protected by default.

A refusal is `{"detail": "<message>"}` with the status the reason earns, plus
`"field": "<name>"` when it is about one input, so a form can put the message
beside it. A body that does not have the route's shape is 422 with a list of
`{loc, msg, type}`; the offending input is never echoed, because the input to
these routes includes passwords.

The same guard that checks access gives every response `Cache-Control:
no-store` and `X-Content-Type-Options: nosniff`, and answers 503 with
`Retry-After` when the database is busy, wherever in the request that
happens. A request body over 3 MB is refused with 413 as its bytes arrive,
before anything parses it (`api.body_limit`). The routes that add a file or
pasted text have limits of their own, named in `api.routes.sources.BODY_RULES`;
so have `POST /mcp` (16 MB) and `POST /mcp/uploads` (25 MB).

The application serves no `/docs`, `/redoc` or `/openapi.json`: those pages
describe every route and load their scripts from another site.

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
- **`/mcp` and `/mcp/...`** are routed to the API application itself, with the
  path whole, not mounted: a mount would take the prefix off and answer the bare
  path with a redirect. The API's guard checks the access key (see *Importing
  sources from a program*).
- **Any other GET** is a file of the build if one has that name, otherwise
  `index.html`, so a client-side route survives a reload. The page is served to
  anyone and is revalidated on each load; it carries a Content-Security-Policy
  that allows only this origin, `X-Content-Type-Options: nosniff` and
  `Referrer-Policy: same-origin`. A signed-out visitor gets the page, the page
  asks the API who is signed in, and the web app sends them to sign-in.

The worker starts with the server and stops with it, in its own thread (see
*Jobs*). The site also runs the API's own lifespan, which runs the MCP server. On shutdown the job in hand is given a few seconds to finish; one that
needs longer is handed back to the queue and runs again on the next start.

**Files that ship with the application.** The migrations (`backend/alembic`)
and prompt templates (`prompts`) are edited in the checkout and copied into the
package when it is built; in the image the web build is copied in beside them.
`paths` looks inside the package first and falls back to the checkout, so the
command works from any directory, installed or not.

**The data directory.** The database, the blob root and the key root default to
`groundscribe.db`, `blobs/` and `keys/` under one directory
(`GROUNDSCRIBE_DATA_DIR`): `var/` in a checkout, `/data` in the container,
`~/.local/share/groundscribe` for a package installed on its own. Each can
still be set on its own.

`serve`, `worker run`, `db upgrade`, `users list`, `users reset` and `storage
prune` take `--data-dir`, which wins over `GROUNDSCRIBE_DATA_DIR`, which wins over
the default. Only `serve` and `db upgrade` make a data directory and a database. The
others use what is there, and where no database with its tables is, they exit with
status 1 instead of making an empty one in the wrong place. For SQLite they print
"No GroundScribe database was found in <directory>. Pass --data-dir or set
GROUNDSCRIBE_DATA_DIR."; for a database server they print "The database
<driver>://<host>:<port>/<name> has no GroundScribe tables. Make them with:
groundscribe db upgrade" (no user name, password or option of the URL). They read
`GROUNDSCRIBE_DATABASE_URL` like `serve` does, so with PostgreSQL the data
directory is only where blobs and keys are.

## Web app

`frontend/src/`:

| Folder | Contents |
|---|---|
| `api/` | The only place that talks to the network: one client, and typed functions per area |
| `app/` | Router, route table and guards, session, header, page layouts, theme |
| `screens/` | One folder per area: `auth/`, `settings/` (model connection, password, sessions, `keys/` for access keys and `accounts/` for administrators), `projects/` (the list of projects), `articles/` (a project's page with its articles and sources, the article switcher in the header, and the screen that sends an old address to the article saved last), `sources/` (project level; where it starts work on an article it asks which, through `useTargetArticle` and `ChooseArticleDialog`), `draft/` (the page that asks for a first draft), `editor/` (with the claims, comments, review, revision, tables and in-editor drafting panels), `tables/` (the dialog that builds a table from a source), `modelCalls/` (the traces of model calls, for a project with a filter by article, or for the account; the addresses of its pages are built in `app/modelCallPlaces.ts`, which the header's menu uses too), `versions/` (history and restore), `export/`, and `shared/` for what forms have in common; one file per screen |
| `editor/` | The rich-text editor: its schema (tables included, written for the document format and not taken from a package), annotations and anchors, commands, toolbar, and conversion to and from Markdown |
| `dev/` | Pages served in development only: the gallery of primitives and an editor playground |
| `ui/` | Form controls, dialog, banner, badges, tabs, table, icons |
| `components/` | Larger shared pieces |
| `styles/` | Design tokens (`tokens.css`), base styles, prose and highlight styles |

**Which project and which article.** A screen of an article is given the two ids from
the address (`projectId`, `articleId`) and holds them as one `ArticleRef`
(`{projectId, articleId}`, `api/articles.ts`; `useArticleRef` keeps it stable). The
functions of `api/` for anything an article owns (document, versions, claims,
comments, edits, revision, review, draft, tables) take it first, and build the
path under `/projects/{project_id}/articles/{article_id}`. What belongs to the
project (sources, a source's tables, traces) takes the project's id alone. The
header (`app/AppHeader.tsx`) shows the project's name, as a link to its page, then
the article's title and **Switch article**, a menu of the project's articles ending in
**New article**; on a phone the same entries are in the **More** menu.
`screens/articles/useArticleHeader.ts` reads the project and its articles for it, and
reads them again when the menu is opened or the open article's title changes (the
project's name follows its first article's title until it is renamed). Every link of
the header, and every item of its menu, moves through the screen's own `goTo` when it has one, so that
the editor can send unsaved text first; a late answer to a request navigates only if the person
is still on the page it was asked from (`navigateFromHere` in `app/router.tsx`).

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

### Routes and what the browser remembers

| Address | Screen |
|---|---|
| `/` | The editor of the article the person was last in, else `/projects` |
| `/projects` | The projects, each with its number of articles and sources; New project opens the editor of its first article |
| `/projects/:projectId` | The project's page: its name (renamable in place), its articles with New article, Open, Rename, Duplicate and Delete, and a summary of its sources |
| `/projects/:projectId/sources` | The sources of the project; what the removal of one asks is read from `GET .../sources/{id}`, which alone says which articles rest on it. Its way on leads to the editor of the project's only article, or of the one the person came from, else to the project's page |
| `/projects/:projectId/articles/:articleId/editor` | The editor |
| `/projects/:projectId/articles/:articleId/versions` | Version history of the article |
| `/projects/:projectId/articles/:articleId/export` | Export of the article |
| `/projects/:projectId/articles/:articleId/draft` | The brief for a draft of the article |
| `/projects/:projectId/model-calls`, `.../:operationId`, `.../:operationId/calls/:callId` | The model calls of the whole project; `?article=` keeps the list to one article, and the operation and call pages under it carry it on, `?job=` keeps it to one job |
| `/projects/:projectId/editor`, `/versions`, `/export`, `/draft` | Addresses from before a project held several articles: they lead to the same screen of the article saved last, with the query string kept, or to the project's page when the project has no article |
| `/settings/...` | Settings; `/settings/model-calls...` shows the model calls of the whole account |

An address with an article of another project, or of another user, shows the
not-found screen, as the server answers 404 for it.

What the browser keeps, besides the safety copies above, is keyed by the article's id
where it belongs to one article, and was keyed by the project's id before articles. Migration 0014
gives a project that existed before it one article with the same id, so these entries
still match without being moved:

| Key | Holds | Kept in |
|---|---|---|
| `groundscribe:unsaved:<userId>:<articleId>:<tabId>` | Unsaved text | `localStorage` |
| `groundscribe:last-article` | `<projectId>/<articleId>` of the article last opened; where `/` leads. When it is missing, the older `groundscribe:last-project` is read: its value is the id of the project and of the article it became, so it names both | `localStorage` |
| `groundscribe:draft-handled:<articleId>` | The draft job that was already inserted or discarded | `localStorage` |
| `groundscribe:brief:<articleId>` | The draft brief that was typed and not sent | `sessionStorage` |
| `groundscribe:rail-collapsed`, `groundscribe:side-panel-collapsed` | Whether each panel of the editor is folded; one choice for the browser | `localStorage` |
| `groundscribe:tab`, `groundscribe:theme` | The tab's id, the theme | `sessionStorage`, `localStorage` |

The first four are removed when their article is deleted, or when its project is (`screens/editor/forgetDeleted.ts`), in the browser that deletes. Another browser forgets where it was last open when the article it names turns out to be gone, and keeps the rest.
