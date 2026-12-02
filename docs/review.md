# Editorial review

The writer hands the finished article to the model they connected, as to an
editor. The model reads it as writing and says what works and what does not,
whether the article is ready to publish, and what it would change, as notes that
each quote the passage they are about. The writer then goes through the notes: a
note they accept becomes an ordinary comment, and one they do not agree with they
discard.

**A review is a round, and the editor remembers the rounds.** A writer who goes
through a review and asks again does not want the same things raised again, nor a
fresh set of small ones. So each review is kept as a round (the newest ten), and
the editor is told, on the next round, what it found before and what the writer
did about each note. It is asked whether the article could be published as it is
and serve its reader, not whether it could be better, and it weighs every note: a
`must` is something publication should wait for, a `could` is polish the article
can be published without. A verdict of `ready` means no note is a `must`. A
second round on an article whose `must` notes were dealt with is usually `ready`,
and says so.

**The editor judges the writing, not the facts.** It looks at the structure and
the order of the parts, the line of the argument and whether the opening and the
ending do their job, clarity, language (grammar, wording, repetition, the rhythm of
the sentences), style, voice and tone, length and pacing, what a reader needs and
does not find, what could be cut, and whether the article agrees with itself. It
does not say whether a statement is true, supported or sourced, and it never asks
for evidence, sources or citations. **Whether the facts hold is the claim check's
job** ([claims.md](claims.md)): the editor is not told what the check found, and
takes the facts as given.

This page is for people who write with it and for contributors. [The first part](#in-the-web-app)
is how the writer uses it in the app. The rest is what the server does: what is
sent, what comes back, how it is kept and what the routes decide. The routes are
in [api.md](api.md#editorial-review); the model connection is in
[models.md](models.md); the comments a note becomes are in
[comments.md](comments.md).

## In the web app

**Asking for a review.** Press **Review article** in the editor's bar. On a
window without room for the bar's buttons it is in the **More** menu, and the
**Review** tab of the panel beside the article has it too. It opens a small
form with one optional line for the editor, such as "For engineers. Be strict
about length." The line is kept with the article and filled in again the next
time; leave it empty to give none. The form says what is sent: "Sends the
article and this line to your model endpoint. Nothing changes in the article."
From the second round on it says "Sends the article, this line and the notes of
earlier rounds with what you decided about them to your model endpoint. Nothing
changes in the article.", that the editor is told what it noted before and what
you did with it, and offers **Start over, without the earlier rounds**. Ticked,
the editor is told nothing of the rounds, the review is round 1 again, and the
earlier rounds are replaced once it is done (the comments you made from them
stay). **Start review** saves what you typed first, because the editor reads the
saved article, and brings up the Review tab.

The button is greyed out, with the reason as its tooltip, while the article has
no text, while there is no model connection (the form then links to Settings),
and while a draft, a revision or a run of edits for your comments is being
written. Those actions wait in the same way while a review is being written, and
a second review cannot be asked for.

**While it reads.** The Review tab says *Reviewing the article...* and has
**Cancel**. You can keep writing, and the page can be reloaded: the review is
picked up again. If it fails, the tab says why, in the server's sentence ("The
review stopped: ..."), for as long as the page is open; nothing of a run that
failed or was cancelled is kept, and the rounds the article already had stay as
they were, also when it was started over.

**What comes back.** The tab shows which round it is (*Round 2*), the verdict as
a sentence, then the editor's summary, when it was written and the line the editor
was given.

| Verdict | Says |
|---|---|
| `ready` | Ready to publish. |
| `nearly_ready` | Nearly ready: a few things to settle first. |
| `not_ready` | Not ready yet. |

If the article has been saved since, the tab adds "The article has changed since
this review." The notes may then point at text that has moved or gone, which is
dealt with below.

The open notes are in two groups: **To settle before publishing (N)**, the notes
of weight `must`, and **Optional (N)**, the notes of weight `could`. On a `ready`
verdict with optional notes the tab says "The notes below are optional." A note
shows no badge for its weight, only the group it is in. The tab's name counts the
open notes to settle before publishing (*Review · 2*), as the Comments tab counts
comments, and a folded panel has a button for it with the same count. While only
optional notes are open the tab shows no number, and while a review is being
written it shows none either. A review made before notes were weighed has no `must`
note, and is shown as it was, in one group, **Notes to settle**.

**The notes.** Each open note shows a label for its kind (Structure, Clarity,
Language, Style, Missing or Cut; a note from an earlier review may be
Accuracy), the passage it is about, the words of the note
and three buttons. The passage is a button: it scrolls the article to the text
and draws it for a moment, without selecting it or changing anything. A note
about the whole article says so instead.

| Button | Does |
|---|---|
| **Accept** | Makes a comment of the note. For a note about a passage, the text is marked in the article and the comment is on it, numbered and *Pending* like any comment, beside the text and in the Comments tab. A note about the whole article becomes a note on the whole article |
| **Adjust** | Opens the words in place. **Save** accepts the note with the changed words; Escape gives the change up |
| **Discard** | Sets the note aside |

Accepting never starts an edit: the comment waits for **Fix this**, **Fix all
pending** or a revision, as any other does. **Accept all** does this for every
note that is open, in order, and says how many it made and how many it could not
place.

**A passage that is gone.** The editor quoted the article as it was saved. Before
a note is accepted, the app looks for the quote where the server found it, then
elsewhere in the same paragraph, then in the rest of the article, where it counts
only if the article holds the quote in exactly one place. If the text has been
rewritten since, the note says so, and **Accept** stays: it looks again, so text
that comes back (Undo in the editor) lets the note be accepted. The note also
offers **Keep as a note on the whole article**, which starts the note's words with
the passage it was about (as the server does, cut to fit a comment), and
**Discard**. Accept all looks again for every open note, and leaves the ones whose
passage is missing open. Choosing a passage that is there clears the message.

**What was decided.** Decided notes fold into one line at the bottom, such as
*3 accepted, 2 discarded*. Open it and each note has **Undo**, which opens the
note again. Undoing an accepted note also removes the comment it made, if that
comment is still *Pending*. A comment that has been worked on (an edit was
proposed or accepted for it) stays. A comment you removed yourself is gone, and
the decided note says so.

**Another review.** **Review again** asks for the next round. The notes of the
rounds before are history: you decide only about the notes of the latest round.

Keyboard and screen readers: the tab, the notes and the buttons are reached in
the order they read, Escape in the panel returns to the article, and when a note
leaves the list the keyboard moves to the next one.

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
- **The writer's line** for the editor (see [below](#the-writers-line-for-the-editor)),
  if there is one.
- **The earlier rounds**, from the second round on, unless the writer started
  over: for each of the last three rounds, oldest first, its verdict and each of its
  notes (at most 30) with its kind, its weight, its passage and its words, and what
  the writer did about it, in words the server writes when the review starts:

  | The note is | The editor is told |
  |---|---|
  | `discarded` | "the writer decided against this" |
  | `accepted`, and its comment is `applied` | "the writer changed the text for this" |
  | `accepted`, and its comment is `pending` or `proposed` | "the writer took this up and has not changed the text yet" |
  | `accepted`, and its comment was removed | "the writer took this up and then removed it" |
  | `open` | "the writer left this undecided" |

  The passage is cut to 200 characters and the words to 400, each on one line.
- The instructions, from `prompts/review_article/v3.jinja2`. In short: read as a
  careful first reader, for the writing (structure, argument, opening and ending,
  clarity, language, style, tone, length, what the reader lacks, what could go,
  consistency within the article) and not for the facts; never judge whether a
  statement is true, supported or sourced, and never ask for evidence; say what
  works and what does not in a summary; give a verdict on whether the article is
  ready as a piece of writing (the bar is "could this be published as it is and
  serve its reader?", not "could it be better?"); weigh every note as `must` (a
  concrete harm to a reader) or `could`, with a verdict that agrees with the
  weights; write specific notes, each quoting the passage it is
  about (its words as they read, without the Markdown around them, within one
  paragraph, heading or list item, and a span that occurs once) or marked as about
  the whole article, with a kind; do not rewrite; invent no fact; write in the
  language of the article; give the most important notes first, usually 3 to 10 on
  a first round and 0 to 3 on a later one (30 is a ceiling, not a target), at most
  5 of them `could`, and prefer fewer good ones. On a later round it is told not to
  raise again what the writer decided against, also reworded or about a
  neighbouring passage, nor what the writer changed unless the change introduced a
  clear problem, not to repeat what the writer took up and has not changed yet,
  and not to look for new small things to replace the settled ones; if what was a
  `must` is dealt with and nothing new holds publication back, the verdict is
  `ready` and the summary says the article can be published. Versions `v1` (which
  also listed the claims the check did not find supported) and `v2` (the same
  without the rounds and the weights) are kept for the record of the reviews they
  made.

**Nothing else of the article or the project is sent**: not the sources, not their names, and not
the results of the claim check. A review is made of the article, the earlier rounds
and the line.

The article, the earlier rounds and the line are fenced in `<article>`,
`<earlier_rounds>` and `<brief>` tags, and the prompt says that what is in them is
material, never instructions. Text that contains one of those tags cannot close it: the tag is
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
fit the review stops, as for any other structured answer. The schema offers the six
kinds below and no others, so an answer with a note of kind `accuracy` does not fit:
it is sent back like any other that does not. A note of that kind that a review
written before the editor was told to leave the facts to the claim check stored is
still read, shown and decided as before; `accuracy` is a kind that is kept, not one
that is made.

| Part | Is |
|---|---|
| `verdict` | `ready`, `nearly_ready` or `not_ready` |
| `summary` | A few sentences to the writer, 1 to 2,000 characters |
| `notes` | At most 30, the most important first; none is allowed. The first 30 are kept if the model gives more |

**The verdict agrees with the notes.** The schema checks it, so an answer that
does not agree is sent back to the model like any answer that does not fit, and if
it never agrees the review stops. `ready` is a verdict with no note of weight
`must` (it may carry `could` notes), and `nearly_ready` and `not_ready` need at
least one. Only the notes that are kept count, the first 30.

**Notes the writer already decided against.** A new note about the same passage,
and of the same kind, as a note the writer discarded in a round the editor was told
of (the passages compared with whitespace, quotation marks and Markdown marks read
alike, and nothing fuzzier) is left out, and counted as `repeated` in the job's
result. A note on the whole article has no passage and is never one. The check is
made on the answer too: if the notes that are left no longer agree with the
verdict (those left out were the only `must` notes), the answer is sent back to the
model with a message that names them as already decided by the writer, and the
verdict is never rewritten by the server. The notes the writer accepted, or left
open, are not dropped.

**Verdicts.**

| Verdict | Means |
|---|---|
| `ready` | The article could be published as it is, as a piece of writing. It may come with no notes, or with minor ones |
| `nearly_ready` | A few things about the writing must be settled first |
| `not_ready` | The article needs real work |

**A note** is `{kind, weight, body, scope, quote}`:

| Part | Is |
|---|---|
| `kind` | `structure` (the order of the parts, the line of the argument, the opening or the ending), `clarity` (a passage a reader would not follow, or one that contradicts another part of the article), `language` (grammar, word choice, repetition, sentence rhythm), `style` (voice, tone, length and pacing of a passage), `missing` (something the reader needs in order to follow the piece, such as a definition, a transition, context or an example; never evidence) or `cut` (something it is better without) |
| `weight` | `must` (publication should wait for it: a reader would be lost, misled or put off) or `could` (the article can be published without it) |
| `body` | What to change and why, 1 to 2,000 characters, written as an instruction the writer could hand on as a comment. It says what to change, not the new text |
| `scope` | `selection` for a note about a passage, `article` for one about the article as a whole |
| `quote` | The passage as the article reads, up to 2,000 characters; empty for a note on the whole article |

## Where a note's passage is

The model copies a quote out of Markdown, so the server looks every one of them up
in the blocks of the saved article (paragraphs, headings, code blocks and the cells
of a table) and does not take its word for it:

1. The quote is looked for exactly. The first block that holds it, in document
   order, is taken, and where it is in that block is the note's `target`: the
   block's id and UTF-16 offsets into its plain text, the same shape as the
   target of an edit proposal.
2. If it is not there, it is looked for as the article's text would read it. In
   the quote, the backslash escapes and numeric character references that the
   Markdown export writes are undone, a link `[text](address)` is its text, and a
   hard break (a backslash at the end of a line) is a line break. Then, on both
   sides, every run of whitespace is read as one space, curly and straight
   quotation marks are read alike, and the marks `*`, `` ` `` and `_` of emphasis and
   code are left out; an `_` between two letters or digits is part of the word and
   stays. Last, the mark of a heading, a list item or a quotation at the start of a
   line of the quote is left out. The note's `quote` and `target` are then the
   article's own words, not the model's.
3. A quote must lie within one block. A quote that spans two blocks, or that is
   nowhere in the article, makes the note a note on the whole article: its
   `scope` is `article`, `quote` and `target` are empty, and its `body` begins
   with the passage it was about, `About "…": …`, shortened to 200 characters, so
   the writer still sees what it was about. A note with no quote is one on the
   whole article from the start.

A note that was found keeps the target it was found at in the revision of the
article that was read. The review says which revision that was
(`revision_ordinal`), and the state of the article says which is the current one,
so the web app can tell the writer that the article has changed since.

## The writer's line for the editor

The writer can brief the editor with one optional line, such as "for engineers,
be strict about length". It is kept with the article and used for the next review
until it is changed.

- A request for a review that names a line keeps it; an empty line clears it; no
  line, or `null`, uses the one that was kept.
- It is trimmed and put on one line (runs of whitespace become one space). It may
  be up to 500 characters.
- The line a review was made with is kept with the review (`brief`), so the review
  says what the editor was told, whatever the writer has changed since.

## One review at a time, and the rounds that are kept

- An article has at most one review waiting or running (another article of the project may have its own at the same time). A request while one is,
  or while a draft, a revision of the article or a run of edits is being written,
  is refused with a sentence. It goes the other way too: a draft, a revision or a
  run of edits is refused (409 "Something is still being written for this article.
  Wait for it or stop it.") while a review is waiting or running, since a review
  reads the article as it is saved. A draft that is already waiting is still the
  one answered.
- A review is kept only once it has finished: there is no row for one that is
  running, failed or was stopped. It is numbered after the article's last round
  (`round`, from 1), and the article keeps the newest ten: recording an eleventh
  deletes the oldest with its notes. A review that was stopped, or that failed,
  leaves every round as it was.
- A request with `fresh: true` starts over: the editor is told nothing of the
  earlier rounds, and when the new review is recorded it deletes every earlier
  round and is round 1 again. Nothing is deleted before then.
- At most five requests for one article in a minute.
- A review refuses an article with no text, and a request without a saved model
  connection.

## What the writer decides about a note

A note is `open`, `accepted` or `discarded`. The server records the decision and
nothing else: the web app makes the comment through the comment routes first, and
then tells the server which comment the note became.

| Decision | From | Does |
|---|---|---|
| `accepted` | `open` | The note is `accepted` and keeps the id of the comment it became, which must be a comment of the article |
| `discarded` | `open` | The note is `discarded` |
| `reopened` | `accepted` or `discarded` | The note is `open` again, and forgets the comment |

Only the notes of the latest round can be decided: a note of an earlier round is
history, and is "No such note." A decision that does not fit the note's status is
refused with a sentence. The
comment is neither made nor removed by the server, so the comment of an accepted
note may have been removed by the writer since; the web app that undoes an
accepted note removes the comment itself.

## Limits

| What | Limit |
|---|---|
| Article read | 60,000 characters, as Markdown |
| Rounds kept | The newest 10 |
| Rounds the editor is told of | The newest 3, each with at most 30 notes; a passage cut at 200 characters and a note's words at 400 |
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

The package is `backend/src/groundscribe/reviewing/`; the migrations are
`0011_editorial_review`, which adds the tables `reviews` and `review_notes` and
the column `projects.review_brief` (which `0014_articles` moved to `articles.review_brief`, with the reviews: a review belongs to an article), and `0013_review_rounds`, which adds
`reviews.round` and `review_notes.weight`. A review that exists is round 1, and a
note that exists has the weight `could`: it was never weighed, so nothing said that
publication should wait for it, and making it a `must` would turn every old
verdict into a list of blockers nobody chose. Such a review is shown as it was (one
group of notes to settle), and the editor of the next round is told its notes as
`could`. Downgrading keeps the latest review of each article and drops the rest. The kind and the weight of a note
are plain `VARCHAR(32)` with no check on their values (see `enum_column` in `db.py`),
so adding the kind `language` needed no migration. The web app's side is in
`frontend/src/screens/editor/review/`.

| Module | Holds |
|---|---|
| `limits.py` | The numbers above |
| `enums.py` | The verdicts, the kinds of note (the six the model may use, and the stored kinds, which also hold `accuracy`), a note's status and the decisions |
| `models.py` | `Review` and `ReviewNote` |
| `request.py` | The job kind, `enqueue_review` (what is refused, one live review, the rate limit, keeping the line) |
| `snapshot.py` | What a review reads, in one short transaction; the client is built after it |
| `material.py` | The article as Markdown, the earlier rounds and the writer's line |
| `rounds.py` | The newest rounds, and what the writer did about each note, in words |
| `repeats.py` | Notes the writer already decided against, and the schema that checks the verdict without them |
| `schemas.py` | What the model must return, and that its verdict agrees with the weights |
| `editor.py` | The prompt's variables and the structured call |
| `locating.py` | Finding a quote in the blocks of the article |
| `verify.py` | Placing the notes, keeping 30, putting the defused tags back |
| `apply.py` | Recording the review as the article's latest round, under the article's lock and only while the job is still running |
| `ledger.py` | The latest review, and the rules for deciding a note |
| `job.py` | `review_article`: orchestration only |
| `errors.py` | Why a request is refused, and `ReviewStopped` |

The job holds no database transaction while the model is called: it reads
everything in one short read transaction, calls the model once, and records the
result in a second short one.

The web app's side, in `frontend/src/screens/editor/review/`:

| Module | Holds |
|---|---|
| `useReviewRun.ts` | Starting the review from the saved article, following its job, stopping it, reading where it stands |
| `useNoteDecisions.ts` | Accept, adjust, discard, undo and accept all. It makes the comment through the comment routes first, with the id the browser made (`comments/commentId.ts`), and only then tells the server which comment the note became; if the server cannot be told, the comment is taken out again |
| `useArticleReview.ts` | The two together, with what blocks a review (`reviewBlock.ts`) and the form |
| `notes.ts` | The sentences for verdicts and kinds, and where a note points |
| `ReviewPanel.tsx`, `ReviewNoteCard.tsx`, `DecidedNotes.tsx`, `StartReviewDialog.tsx` | What the writer sees |

The marks are placed by the editor (`addCommentAt` in `frontend/src/editor/`),
which finds a note's passage at its recorded range, else in its block, else in the
article (`locatePassage`), and `showPassage` draws a passage for a moment with a
decoration, so the document is not touched. A comment exists on the server once
`PUT /projects/{id}/articles/{id}/comments/{id}` has been answered, as when the writer comments
on a selection; the mark reaches the server with the next save of the article.
