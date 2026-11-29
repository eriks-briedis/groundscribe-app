# Claims and evidence

A **claim** is a factual sentence of an article that the writer, or later a
model, has marked. Marking it adds a `claim` mark to the text in the document,
carrying only an id. Everything else about the claim lives on the server in
rows keyed by that id: whether it is supported, which passages of which
sources are linked to it, why, when it was last assessed, and what has
happened to it since. The document never holds a state, so a check finishing
does not change the article.

**Checking by a model is a separate step and is not built yet.** What exists
is the record: claims are created from the marks in the document, evidence can
be linked by hand, a finding can be resolved, and every state below is kept
correct when the text or a source changes. The routes are in
[api.md](api.md#claims); how the pieces fit is in
[architecture.md](architecture.md#claims).

## The six states

| State | Meaning | What the writer can do |
|---|---|---|
| **Unchecked** | No current assessment | Link evidence, resolve, or leave it |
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
| A source is deleted, or becomes a draft | Evidence-linked, contradicted, resolved | Needs rechecking (a resolution is cleared) | "The linked source is no longer available." |
| The mark leaves the document | Any | Unchanged, but no longer counted: the claim is *detached* | |
| The mark comes back (undo, or restoring a version) | Any | As it was, with the same rule for changed words | |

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
| `sync` | `reconcile`: the claims of a project made to agree with a saved document, in the save's transaction |
| `staleness` | `EvidenceWatcher`: links and claims reacting to a source being read again, deleted or made a draft |
| `evidence`, `resolution` | Linking and unlinking, resolving and reopening |
| `history` | Writing a claim's events |
| `ledger` | Reading the records, and the operations a checking step uses: `create_pending` and `record_check` |

When a model-driven check is added it records its work through
`ClaimLedger.record_check(claim, text_hash=..., ...)`, which refuses a result
for words that have changed, and `ClaimLedger.create_pending` for a claim it
found that is not marked yet; it links passages it found through
`EvidenceLinks.link` with `attached_by=model`. It enqueues its own job: nothing
in this package does.
