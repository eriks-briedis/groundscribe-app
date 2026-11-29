# Comments and proposed edits

A **comment** is an instruction the writer leaves on selected text: "make this
shorter", "say what the figure is for". The model they connected answers it with
a **proposed edit**: the text it would put in place of the selection, stored for
the writer to accept or reject. Nothing is changed until the writer accepts, and
then it is the web app that changes the text.

This page is for people who use comments and for contributors. The routes are in
[api.md](api.md#comments); the model connection is in [models.md](models.md);
how the pieces fit is in [architecture.md](architecture.md#comments-and-edits).

## What a comment is

Selecting text in the editor and commenting puts a `comment` mark on it. The mark
carries only an id, which the web app makes (a UUID in lower case); the words of
the comment live on the server, in a row with that id:

| Part | Is |
|---|---|
| Words | What the model should do, 1 to 2,000 characters once trimmed |
| Quote | The selected text when the comment was made, up to 2,000 characters; kept for showing the comment when its text is out of sight, and never changed |
| Status | `pending`, `proposed` or `applied`, see below |
| Error | A sentence from the last attempt that did not end in an edit, or none |

Several comments may cover the same text. A comment whose mark has left the
article (the text was deleted, or the editor undone) is *detached*: it keeps its
words, its status and its proposals but is not listed, and it comes back, as it
was, when a save holds its mark again. Restoring an earlier version of the
article does the same. This is the rule claims follow too
([claims.md](claims.md#when-a-state-changes-by-itself)). A mark for which nobody
made a comment is ignored.

An article holds at most **200** comments whose marks are in it.

## What a comment covers

The *scope* of a comment is read from its mark in the saved article.

| The mark | The scope |
|---|---|
| Inside one block | The marked range of that block, from its first marked character to its last (a gap in the middle is part of it) |
| In several blocks | Those blocks, whole, and every block between the first and the last |

A block here is a paragraph, a heading or a code block. A paragraph in a list item
or a quotation is a block like any other; the list or the quotation around it is
not part of the text that is sent or replaced.

### Comments that are answered together

A run answers comments whose scopes **intersect** together, with one edit for the
union of their scopes:

- two ranges in one block intersect when they share a character; ranges that only
  touch, one ending where the next begins, do not;
- a range and a run of whole blocks, or two runs of whole blocks, intersect when
  they share a block.

A comment that bridges two groups joins them. The union of ranges in one block is
the range from the smallest start to the largest end; any other union is the
consecutive blocks from the first touched to the last. The instructions of a
group are given to the model together, numbered in the order of their places in
the article, and the model is told to carry all of them out in one rewrite.
Comments that do not intersect are answered separately, even in the same block.

## Asking for edits

`POST /projects/{project_id}/comments/fix` asks for edits for the comments that
are waiting, or for those named. It takes the comments that are in the article
and `pending`; at most **50** in a run (without names, the 50 oldest). A run is a
background job; the web app follows it through the job's events. One run at a
time per article, and six requests a minute.

The run reads the saved article, so what the writer typed since the last
autosave is not in it. A comment whose mark is not in the saved article is
skipped: its error says "The commented text is no longer in the article."

## What is sent to the model

Through the writer's saved connection, and no other, one call for each group:

- the numbered instructions;
- the passage, as Markdown, and the whole article as Markdown with the passage
  marked in its place (`<passage>` and `</passage>`). When the article is longer
  than 24,000 characters, the headings of the parts left out (up to 3,000
  characters) and the blocks nearest the passage on either side, as many as fit;
- up to 12 passages of the writer's sources, up to 16,000 characters in all, each
  cut at 2,000 characters: first the passages already linked to claims inside the
  passage, then the best word matches for the passage and the instructions;
- the rules below.

A passage over 12,000 characters of Markdown is not rewritten in one go: its
comments get the error "The commented text is too long to rewrite in one go.
Comment on a shorter passage." and no call is made.

The Markdown is that of the text blocks alone: bold, italics, code, links, `#`
headings and code fences. Annotation marks and block ids are never written.

Nothing of another project or another user is sent. The call is recorded under
one operation of kind `propose_edits`, without the connection's key.

### What the model is asked

- Rewrite only the passage, and return the replacement for it and nothing else.
- Keep facts, numbers, names and qualifications unless an instruction asks to
  change them.
- Never add a fact, figure, example, experience, quotation or source that is not
  in the passage, the article, the instructions or the source passages. When an
  instruction needs one that is not there, do the rest and say what is missing in
  `note`.
- For a passage inside one block, answer with inline Markdown only. For whole
  blocks, answer with block Markdown. An empty replacement deletes the passage.
- Changes the rewrite makes necessary elsewhere go in `elsewhere`, at most 3,
  each with an exact quote of words from one block outside the passage, what they
  should say, and a sentence of reason.

The answer is `{replacement, note, elsewhere: [{quote, replacement, reason}]}`,
validated against a schema; an answer that does not fit goes through the
generator's repair ladder like any other.

## What is verified

The code does not take the model's word for any of it.

- **The shape.** For a passage inside one block the replacement must be one
  paragraph's content: no heading, list, quotation, code fence, rule or blank
  line. Otherwise the answer is sent back and, if the ladder is spent, the group
  fails.
- **A change.** A replacement equal to the passage, apart from spacing, is no
  edit. The comments get the error "The model proposed no change. Reword the
  comment and try again."
- **Suggestions for other places.** Each quote must occur exactly once in the
  plain text of the article outside every passage of the run, and inside one
  block. The edit must be one paragraph's content and must change something.
  Otherwise the suggestion is dropped without a word to the writer, and the log
  counts it. At most three are kept per group; one that overlaps an earlier one is
  dropped.
- **Figures.** Every number in the replacement that is stated neither in the
  passage, the instructions nor the source passages shown is listed in the
  proposal's `unverified_figures`, for the writer to look at. Digits in a link's
  address are not figures. Comparing is by value: `6` and `6.0` agree.
- **The text still there.** Each proposal is stored in a short transaction, under
  the project's lock, and only if the text at its place is as the run read it. If
  the passage changed meanwhile, the proposal is stored as out of date (`stale`)
  and its comments wait again with the error "The text changed while this edit was
  being written. Fix it again on the current text." A suggestion for text that
  changed is dropped. If a comment of the group was removed, reworded, answered
  or detached meanwhile, nothing is stored for the group, and its comments are
  counted as skipped.

## What a proposal is

| Part | Is |
|---|---|
| Target | `{kind: "range", block_id, start, end, quote}`: UTF-16 offsets in the plain text of one block, as the editor's anchor; or `{kind: "blocks", block_ids, quote}`: whole blocks in order, `quote` being their plain texts joined by a blank line |
| Original | Markdown of the text it replaces, as it was sent |
| Replacement | Markdown; empty deletes the text |
| Note | What the model did, or what it could not do because the sources do not say it |
| Unverified figures | See above |
| Revision | The saved revision of the article it was written against |
| In scope | False for a suggestion about text the comment does not cover; such a suggestion is linked to the comments of the group that produced it |
| Comments | The comments it answers: one, or those of a group |

When the writer asks again for a comment, the suggestions an earlier run left for
it that nobody decided are rejected: the new run answers it anew.

## Statuses and decisions

A proposal is `pending`, `accepted`, `rejected` or `stale`. A comment is
`pending` (waiting for an edit), `proposed` (an edit waits for the writer) or
`applied`.

The web app tells the server what the writer decided with
`POST /projects/{project_id}/proposals/decisions`. Accepting is the web app
replacing the target in the editor with the replacement, so the comment's mark
stays on the new text, and then saying so; the ordinary autosave stores it.

| Decision | Allowed from | The proposal becomes | Its comments |
|---|---|---|---|
| `accepted` | pending | accepted | `applied` |
| `rejected` | pending, stale | rejected | `pending`, unless another pending or accepted proposal still answers them |
| `undone` | accepted | pending | `proposed` |
| `stale` | pending | stale | `pending`, with the error above |

Only a proposal for text inside the comment's passage changes its comments. A
suggestion for text elsewhere is decided on its own and leaves them as they are.
Decisions in one request are made in order, and all of them or none: one that is
not allowed (409) or names an edit that is not the project's (404) refuses the
request and none is kept.

A comment is changed and removed by the writer:

- changing the words of a comment rejects the proposals waiting for it and makes it
  `pending` again. New words for a comment whose edit was accepted are refused
  (409): the accepted text is history, so the writer adds a new comment;
- removing a comment rejects the proposals waiting for it alone. One shared with
  another comment stays, for the other comment.

The article's list of proposals shows those that are pending, accepted or out of
date and whose comments are all in the article. A rejected one is history.

## When something goes wrong

- **A group's answer cannot be used** (not JSON, not the schema, cut off by the
  output budget, or declined): that group's comments get a sentence as their
  error, and the run goes on with the next group.
- **The endpoint fails** (an error, a rejected key, a timeout): the run stops
  with one sentence beginning "The edits stopped: ", keeping the groups already
  stored. The comments not yet answered are left as they were.
- **No connection, or its key cannot be read, or the installation does not allow
  the endpoint:** the run stops with a sentence, and no model is called.
- **Cancelling** (`DELETE /projects/{project_id}/comments/fix`) is looked at
  between groups. Proposals already stored stay.
- **Anything unforeseen** fails the job with "The edits stopped because of an
  unexpected error. Try again." The log keeps what it was.

The run's state, in the comment list, tells the last run's outcome: how many
comments were answered, failed and skipped, and why it stopped.

## Limits

| What | Limit |
|---|---|
| Comments in an article (marks in the text) | 200 |
| Words of a comment | 2,000 characters |
| Quote kept with a comment | 2,000 characters |
| Comments in one run | 50 |
| Requests for edits per article | 6 a minute |
| Suggestions for other places, per group | 3 |
| Decisions in one request | 100 |
| Article sent with one group | 24,000 characters of Markdown |
| Outline of what is left out | 3,000 characters |
| Passage to rewrite | 12,000 characters of Markdown |
| Source passages | 12, 2,000 characters each, 16,000 in all |

## What the server never does

- It never changes the article. A proposal is text on a shelf; the web app applies
  it, and the writer's own save stores it.
- It never calls a model except through the writer's saved connection, and never
  on its own: a model is called only by a run the writer asked for.
- It never sends anything of another article or another user.
- It never passes off a number it cannot find: a figure that nothing supplied is listed
  as unverified, not removed and not believed.
- It never overwrites newer text: a proposal for text that changed is stored as
  out of date.
- It never guesses where a suggestion goes: a quote it cannot find exactly once
  outside the commented text is dropped.

A proposal is an aid. A model can still write what the sources do not say, in
spite of the instruction; claim checking is how the writer finds out, and the web
app checks the article again after an edit is accepted.

## For contributors

The comments are in `backend/src/groundscribe/comments/` and the job in
`backend/src/groundscribe/editing/`.

| Module | Holds |
|---|---|
| `comments/enums.py`, `models.py` | The statuses, the `comments`, `edit_proposals` and `edit_proposal_comments` tables, and the shapes of a target |
| `comments/limits.py`, `errors.py` | The numbers above, and why a request is refused |
| `comments/sync.py` | Reconciling comments with the document on every save and restore |
| `comments/ledger.py` | Making, changing and removing a comment |
| `comments/proposals.py`, `decisions.py` | Reading proposals, what deciding one does to its comments, and the table of allowed decisions |
| `editing/request.py` | Which comments a run covers, and asking for one |
| `editing/snapshot.py` | What a run reads, in one short transaction (the article, claims and sources as a check reads them, and the comments) |
| `editing/scopes.py` | Where each comment's text is, and which comments are answered together: pure |
| `editing/material.py` | What the model is given for a group, and its budgets: pure |
| `editing/proposer.py` | The schemas and the call |
| `editing/verify.py` | What of the answer is kept: pure |
| `editing/apply.py` | Storing a group under the project's lock, and only if the text is still there |
| `editing/job.py` | `propose_edits`: orchestration only |
| `document/annotations.py` | `extract_pieces`: every unbroken stretch of a mark, where `extract_annotations` places only the first |
| `document/markdown.py` | Markdown for a block or part of one |

The job holds no database transaction while the model is called: it reads
everything in one short read transaction, builds the client after that has
ended, and then writes one short transaction per group.
