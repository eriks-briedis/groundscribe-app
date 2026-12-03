# Claims and evidence

A **claim** is a factual sentence of an article that a check has found. The web
app marks it: a `claim` mark is added to the text in the document, carrying only
an id. The writer has no way to mark a sentence by hand; claims come from a check
of scope `all`, which finds the article's new factual sentences, while the
automatic `open` check only judges the claims that exist. Everything else about the claim lives on the server in
rows keyed by that id: whether it is supported, which passages of which
sources are linked to it, why, when it was last assessed, and what has
happened to it since. The document never holds a state, so a check finishing
does not change the article.

A claim belongs to one article. The sources are the project's, so every article of a
project can link its claims to the same passages: when a source is replaced, made a draft
or deleted, the claims that rest on it are brought up to date in **every** article of the
project, each in its own history. A claim's id is the id of its mark and is not used twice,
so a mark whose id is another article's claim (a pasted paragraph, say) is not a claim of
this article, and a copy of an article carries none of the marks.

Claims are proposed by a check and marked by the web app, and a mark in a saved
document is what the server counts; evidence can be linked by hand or by a check; a finding can be resolved; and
every state below is kept correct when the text or a source changes. A check by
a model is [described below](#how-checking-works). The routes are in
[api.md](api.md#claims); how the pieces fit is in
[architecture.md](architecture.md#claims).

## The six states

| State | Meaning | What the writer can do |
|---|---|---|
| **Unchecked** | No comparison with the sources: the sentence was never checked, or a check read it as not a factual claim (opinion, interpretation) and found nothing to compare | Link evidence, resolve, or leave it |
| **Evidence-linked** | Supporting material is attached and can be opened. A link shows where to look; it does not certify that the passage supports the sentence | Open the passage, link more, remove a link |
| **Needs rechecking** | The sentence or its source changed after the last assessment, or evidence was linked that has not been checked | Link evidence, change the sentence back, resolve |
| **Potentially unsupported** | No adequate support was found in the supplied material. This is not the same as false | Link evidence, change or qualify the sentence, resolve |
| **Contradicted** | Supplied evidence appears to disagree with the sentence. Which of the two is right is not decided | As above |
| **Resolved** | The writer decided to keep the sentence as it is, for a stated reason | Reopen it |

Each state comes with a sentence saying why (`reason`), which the web app
shows beside the state.

## When a state changes by itself

Only these things change a claim's state without the writer asking for it, and
each leaves a line in its history.

| What happens | Claim was | Becomes | Why it says |
|---|---|---|---|
| The words of the sentence change | Evidence-linked, potentially unsupported, contradicted | Needs rechecking | "The sentence was changed after it was last checked." |
| The words change | Resolved | Needs rechecking, and the resolution is cleared | the same |
| The words change | Unchecked, needs rechecking | Unchanged | |
| The words are changed back to what was last checked | Needs rechecking, only because of the edit, with no stale link | What that check found | what that check said |
| The text is moved, or only its formatting, spacing or position changes | Any | Unchanged | |
| A source is replaced and a linked passage is no longer there as it was | Evidence-linked, contradicted | Needs rechecking | "The source passage changed after this was last checked." |
| The same | Resolved | Needs rechecking, and the resolution is cleared | the same |
| A source is replaced and the linked passage is there unchanged, even if it moved | Any | Unchanged; the link follows the passage | |
| A later revision has the passage again, unchanged (the original file put back after a wrong one) | Needs rechecking, only because that passage was gone, with nothing else done to the claim since, and every link live again | What the last check found (evidence-linked or contradicted) | what that check said |
| The same, but the claim was edited, checked, resolved or linked since, or another link is still stale, or it was resolved before the passage went | Needs rechecking | Unchanged, until a check | |
| A source is deleted | Evidence-linked, contradicted, resolved | Needs rechecking (a resolution is cleared) | "The linked source is no longer available." |
| A source becomes a draft | Evidence-linked, contradicted | Needs rechecking | the same |
| A source becomes a draft | Resolved | Unchanged: the resolution stays, and the history notes it | |
| A draft becomes a source again | Needs rechecking, only because it became a draft, under the same conditions as for a passage that comes back | What the last check found | what that check said |
| The mark leaves the document | Any | Unchanged, but no longer counted: the claim is *detached* | |
| The mark comes back (undo, or restoring a version) | Any | As it was, with the same rule for changed words | |

A link that went stale is looked for again, by the hash of its passage, each time
the source gets a revision that has been read and each time a draft becomes a
source again. A draft that is replaced keeps its links stale: it is not evidence.
When a claim cannot be put back safely, it stays "needs rechecking" and the next
check clears it. Nothing here asks a model.

"The words" are compared after Unicode normalisation, with every run of
whitespace read as one space and the ends trimmed. Case and punctuation count:
"6 of 10 tests passed" and "9 of 10 tests passed" are different sentences, and
"6 of  10" is the same as "6 of 10". A source passage is compared by the hash
of its text, which the reading of the source already stored.

What the writer does:

| Action | Effect |
|---|---|
| Link a passage | The link is kept as the writer's own citation. The claim becomes *needs rechecking* until a check has seen the passage, except that a link to a whole file that cannot be read (with a note saying what it shows) makes it *evidence-linked*. A resolved claim stays resolved |
| Remove a link | An evidence-linked or contradicted claim becomes *needs rechecking* |
| Resolve | An open claim becomes *resolved*, with one of four reasons (the source is wrong or out of date; there is evidence that cannot be added as a source; it is the writer's interpretation; something else, which needs a note) and an optional note |
| Reopen | A resolved claim becomes *needs rechecking* |

## How checking works

A check is a background job that the writer asks for (`POST
/projects/{project_id}/articles/{article_id}/claims/check`) or that the web app asks for by itself: it
runs an `open` check after a pause in writing, and another after a check that had to
discard results. The server never starts one on its own, and a source being added or
changed only leaves claims waiting for a check. A check uses the writer's saved model
connection and no other, and it never blocks typing, saving or export.

**What a check covers** depends on its scope:

| Scope | Finds new claims | Judges |
|---|---|---|
| `all` | Yes, in the whole article | Every claim in the article except resolved ones |
| `open` | No | Only the claims whose answer may have changed, see below |
| `claims` | No | Exactly the claims named. A resolved claim is judged only when it is named, and stays resolved: the assessment is kept beside the writer's decision |

**What `open` judges.** The web app asks for it after every pause in writing, so it
leaves alone what a check has already settled. A claim is judged when

- it *needs rechecking*, or
- it is *unchecked* and has never been assessed (a claim a check found while
  there were no sources), or
- it is *potentially unsupported*, or *unchecked* after a check read it as not a factual
  claim, **and** a source's text was read after that assessment (a new source can hold
  what was missing), or its words or its links are not what the assessment had.

It does not judge a claim that is evidence-linked, contradicted or resolved, nor a
claim a check already found unsupported when nothing has changed since. A claim is
dated by the moment its check read the article and the sources, not the moment the
result was written, so a source that became ready while a check was running is one
that check did not see.

**With no source text.** An article can be drafted before it has sources. A check of
scope `all` then still finds the assertions and creates each as an *unchecked* claim
with the reason "No sources yet. Add a source to check this.", with no assessment and
no evidence. Its result says `note: "no_sources"` and counts them as `proposed`. A
check of scope `open` or `claims` has nothing to judge against, calls no model and says
only `note: "no_sources"`. When a source is read later, an `open` check judges those
claims, because they were never assessed.

**Two steps.**

1. *Finding assertions* (scope `all`). The model is given the article's text
   blocks, minus code and minus text that a claim already covers, and is asked
   to copy out the passages that are factual assertions: measurements, counts,
   dates, results, what something did or contained. It is told to leave out
   opinion, interpretation, recommendations, questions, figurative language,
   headings and quotations, and to leave something out when it is unsure. A sentence
   the writer took out of the article (a claim whose mark was removed, which is how
   "Not a factual claim" works) is not proposed again as long as its words are the
   same; it is counted among the rejected detections.
2. *Judging each claim.* For every claim, and for every assertion found, the
   check collects candidate passages: the passages already linked to it that are
   still as they were, and the five best word matches in the writer's sources, at
   most eight in all. A claim that no passage mentions is not sent to the model;
   it is potentially unsupported, with the reason "No passage in the supplied
   sources mentions this." The others are sent to the model in groups with their
   passages.

**What the model is asked, and what it is not.** For each claim it chooses one of
four verdicts, using only the passages shown for that claim: *supported* (a
passage states the same thing about the same subject, with every figure, unit,
name, date and qualifier matching), *contradicted* (a passage states something
about the same subject that cannot be true together with the claim),
*not supported* (the passages do not settle it) and *not a factual claim*. For
the first two it names one passage and copies the words of it that show why. It
writes one or two sentences to the author. It is not asked whether the claim is
true, it is told to use no outside knowledge, and it is told never to say a
claim is false: a finding says what the supplied sources show.

**Safeguards in code.** Nothing the model says is recorded unless it holds up.

- *Exact quotes only.* A passage found in the article must occur in the
  paragraph it names, exactly and once, and must not overlap an existing claim
  or another finding. A quotation from a source must be in the passage it is
  attributed to (after whitespace is collapsed). A link is only made when both
  hold; otherwise the claim is potentially unsupported with the reason "The model
  pointed to a passage that could not be verified, so no link was made."
- *The figure cross-check.* Every figure in a claim judged *supported* must
  appear, as a number, in the passage quoted: `6` equals `6.0`, `1,200` equals
  `1200`. Otherwise the claim is potentially unsupported with the reason "The
  linked passage does not contain the figure 9." Only digits count; number words
  are not figures, and neither is a digit inside a word such as `Q3` or `v2`.
- *The text-hash guard.* A check reads the article at one revision and writes
  minutes later. Each result is written only if the sentence still has the words
  it was judged for. A sentence the writer changed meanwhile keeps its state; its
  result is discarded and counted. The same holds for a claim whose mark was
  removed meanwhile.
- *The links guard.* A result is also written only if the claim has the very links it
  had when the check read it. Attaching or removing evidence while the model was
  working, or a link going stale, is something the model never saw, so its result is
  discarded and counted instead of replacing "needs rechecking".
- *Proposals are discarded when their paragraph changed.* A claim the check
  found is created, with its assessment, only if its paragraph is still exactly
  as it was read, nothing now covers its words, and the source passage it rests
  on still exists in the source's current revision.
- *What the model never decides.* It does not choose which claims exist in the
  database, which passages are candidates, or what is linked.

A claim the check found is *proposed*: it exists on the server with a place
(`pending_anchor`), and is not part of the article until the web app marks the
sentence and saves. A proposal that is not placed within 30 minutes, or whose
paragraph no longer holds its words, is removed the next time a check proposes
something. A proposal can also be discarded by hand.

**What is sent to the model endpoint.** To find assertions: the text blocks of
the article, in groups of at most 12 blocks or 6,000 characters. To judge: each
claim's text with up to 8 passages of the writer's sources (each cut to its first
2,000 characters), in groups of at most 6 claims or 12,000 characters of
passages. Nothing else of the article, no claim of another article, no source
that is a draft, no file that could not be read as text, and nothing from any
other user. Each call is recorded under one operation of kind `check_claims`,
without the connection's key.

**Limits.**

| What | Limit |
|---|---|
| Blocks per finding call; characters per finding call | 12; 6,000 |
| Fewest words in a block that is sent; in a passage found | 4; 3 |
| New claims found by one check | 60 (the result says `capped: true` if there may be more) |
| Candidate passages per claim | 5 by word match, 8 in all |
| Claims per judging call; characters of passages | 6; 12,000 (one passage: 2,000) |
| A proposal waits to be placed | 30 minutes |
| Check requests per article | 6 a minute |
| Claims named in one request | 200 |

**When something goes wrong.** If the endpoint fails (an error, a refusal, an
answer that stays invalid after repair, a timeout), the check stops, says why in
one sentence ("The check stopped: ..."), and does not guess. What earlier groups
of claims had already recorded stays; nothing further is applied. The same
sentence is given when the connection was removed after the check was asked
for, and when its saved key can no longer be read on this server ("The saved key can no
longer be read on this server. Enter the key again in Settings."). A prompt that fills
the model's context window fails the check with "The prompt did not fit the model's
context window." Anything unforeseen, a database error included, ends the check with
"The check stopped because of an unexpected error. Try again."; the log keeps what it
was and the writer is not shown it. A cancelled job stops after the group in hand. A
check that had to discard a result because the text or the links changed still ends
normally and does not run again by itself; the web app asks for an `open` check again
when it sees that a check discarded results, and after the next pause in writing.

**Limits of checking.** A check is an aid to inspection, not a guarantee.

- It sees only the sources the writer supplied. "Not supported" means those
  sources do not settle it, not that the sentence is false.
- Passages are found by words. A passage that says the same thing in different
  words may never be shown to the model, and the claim then reads as unsupported.
- Figures are matched as digits. "A third" and "33%" are different to the check,
  and so are "1.5 million" and "1,500,000".
- A model can be wrong in either direction: it can miss a mismatch that the
  figures do not show, call an unrelated passage support, or flag a sentence
  that is fine. The quotation and figure checks catch some mistakes, not all.
- A link shows where to look. It does not certify the claim, and the check does
  not read the whole source, only the passages found for the claim.
- Only the article's text blocks are read, and a claim split by formatting is
  covered by its first unbroken piece. The cells of a table are not read: a cell
  holds a value, not a sentence ([tables.md](tables.md)).

**The writer's own links.** A passage the writer linked stays theirs: its `attached_by`
is `author` and a check never removes it. When a check's verdict rests on that very
passage, the link also says what the check found: its `stance` becomes `supports` or
`contradicts` and its `quote` the words the check verified, so the claim's only card
reads "Linked by you. Supports." instead of an unchecked citation. The writer's own quote
(none, if they gave none) is kept. When a later check's verdict rests on another passage,
or on none, the link goes back to stance `cited` with the quote it had, and the history
says so. A verdict that rests on a passage the claim is already linked to is recorded even
when the writer holds the most links a claim may have.

## What never happens

- **Saving never dismisses a finding.** A save reconciles the claims with the
  new text as described above; a contradicted or unsupported claim stays so
  until the sentence or its evidence changes, or the writer resolves it.
- **Nothing blocks saving or export.** A finding is information. The routes
  that change a claim are never needed to save or export an article.
- **A link is not a certificate.** Linking a passage records where to look. It
  never marks a claim as supported.
- **An old result never overwrites newer text.** A check records its outcome
  against the hash of the words it read; if the words have changed since, the
  result is refused and nothing is written.
- **A model is never reached except through the writer's saved connection**, and
  never falls back to another.
- **Another article's claims are not reachable.** A mark whose id belongs to a
  claim of another article is ignored, whoever owns it.

## What is kept

- A claim keeps its state, links and history when its mark is removed from the
  article, so undoing the removal, or restoring an earlier version, brings it
  back as it was. Removing the mark only stops it being counted.
- A link points at a source, a revision of it, and a passage of that revision,
  with the passage's hash as it was when linked. It is *stale* when the passage
  is no longer in the source's current revision as it was. A replaced source
  keeps its earlier revisions, so the passage can still be opened.
- Every claim has a history, oldest first, one sentence per event: marked as a
  claim, edited, checked, a passage linked or removed, a source changed,
  resolved, reopened, removed from the article, back in the article. Each says
  who caused it (the writer, a model, or the system) and which revision of the
  article was current. Resolutions stay in it.
- At most 10 passages can be linked to one claim.

## Marks the server ignores

A claim id has the shape of a block id: ten characters from `a-z0-9`. A mark
with any other id was not handed out by the editor and is treated as inert, as
[document-format.md](document-format.md#annotations) says of an id with no
record. When one id marks several pieces of text, they are one claim whose text
is the pieces joined in document order.

## For contributors

The code is in `backend/src/groundscribe/claims/`:

| Module | Does |
|---|---|
| `enums`, `models`, `errors`, `limits` | The vocabulary, the three tables (`claims`, `claim_evidence`, `claim_events`), the refusals |
| `hashing` | `claim_hash`: what makes two wordings the same |
| `sync` | `reconcile`: the claims of an article made to agree with a saved document, in the save's transaction |
| `staleness` | `EvidenceWatcher`: links and claims reacting to a source being read again, deleted, made a draft or made a source again |
| `evidence`, `resolution` | Linking and unlinking, resolving and reopening |
| `history` | Writing a claim's events |
| `ledger` | Reading the records, and the operations a checking step uses: `create_pending`, `record_check`, and removing proposals that were never placed |

The model-driven check is in `backend/src/groundscribe/checking/` and records
its work through `ClaimLedger.record_check(claim, text_hash=..., ...)`, which
refuses a result for words that have changed, and `ClaimLedger.create_pending`
for a claim it found that is not marked yet; it links passages through
`EvidenceLinks.link` with `attached_by=model`. Nothing in the `claims` package
calls a model or enqueues a job.
