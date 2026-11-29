# User guide

This guide is for the people who write in GroundScribe. It follows the order
of a normal piece of work: a project, its sources, a model connection, a first
draft, writing, checking claims, comments, and export. For each task it says
what happens and what, if anything, is sent to your model.

For setting GroundScribe up, see [installation.md](installation.md). For how
accounts and sign-in work, see [accounts.md](accounts.md). Each section links to
the page that has the detail.

## What is sent to the model

A model is called in four situations: testing the connection, drafting,
checking claims and fixing comments. You press a button for each, except that
the claim check can also run by itself after a pause ([section 6](#6-claims)). Everything
goes to the endpoint of **your** connection and to no other. Nothing is sent
while you type, save or export.

| What you do | What is sent to your endpoint | What is never sent |
|---|---|---|
| Projects, sources, writing, versions, export, accounts | Nothing | |
| Test the connection | A few small requests with fixed text, and your key | Anything from your projects |
| Draft | The brief you typed; the text of the sources you ticked (all of it up to 60,000 characters, else the passages that match your brief best); optionally the start of your own earlier drafts, up to 6,000 characters, as a sample of your voice | The article as it is now, your other projects, other people's work |
| Check claims | The article's text blocks, to find factual sentences; each claim with up to eight passages of your sources, to judge it | Anything that is not a text block, sources marked as drafts, files that could not be read, other projects |
| Fix comments | For each group of comments: your instructions, the commented passage, the article as Markdown (up to 24,000 characters), and up to twelve source passages | Other projects, other people's work |

What is sent goes to whoever runs the endpoint. If it is a hosted service, that
service sees it. A model on your own machine or network keeps it there.

Your key is sent only in the header the provider documents, and is never
returned by the application, written to a log or shown again after you save
it. The server keeps a record of each model call, its request and reply, in its
data directory, with anything shaped like a credential removed. No screen shows
these records, and they belong to your account.

Details: [models.md](models.md#what-is-sent-and-when),
[drafting.md](drafting.md#what-is-sent-to-the-model),
[claims.md](claims.md#how-checking-works) and
[comments.md](comments.md#what-is-sent-to-the-model).

## Moving around

The bar at the top shows the project you are in with its screens: **Sources**
and **Editor**. The editor's own bar has **Draft**, **Versions** and
**Export**. **Settings** (model connection, password, sessions) is at the top
right, and administrators also see **Accounts**. The theme switch beside it
offers Auto, Light and Dark.

## 1. Projects

A project is one article, with its sources, versions and findings. It is
private to your account: no other user, an administrator included, can open it.

- **Create** one with **New project** on the Projects page. It starts with an
  empty page and needs no model. Dropping files on the Projects page starts a
  project with those files as its sources.
- **The title** follows the article's first heading until you rename the
  project. Rename it from its row on the Projects page.
- **Each row** shows the number of sources, the revision, the word count, when
  it was last edited, and how many claims are contradicted, unsupported or
  waiting to be rechecked.
- **Delete** removes the article, all its versions and its sources. It cannot
  be undone.

Nothing is sent to a model by any of this.

## 2. Sources

A source is a file, or text you paste, that the article should rest on: notes,
a report, a table of results, an earlier draft. Open **Sources** in a project,
then drop files on the page, press **Choose files**, or press **Paste text**,
give it a name and add it.

**Formats.** Markdown, plain text (including code and configuration files),
CSV and TSV, PDF and Word (`.docx`) are read. A passage is addressed by line
for text, by page and paragraph for a PDF, by paragraph for Word and by row for
a table. Anything else is stored and can be cited by hand, see below. The full
table is in [sources.md](sources.md#what-can-be-added).

**Limits.** A file may be 25 MB, pasted text 2,000,000 characters, and a
project holds 200 sources. More limits are in [sources.md](sources.md#limits).

**Reading.** Reading a file takes seconds, in the background, with plain code
and no model, so you can start writing at once. Each source then says what it
is:

| Shown | Meaning |
|---|---|
| Reading | Not finished yet. It cannot be used until it is. |
| Ready, with a number of passages | The text was read. It can be opened with **Read**, searched, drafted from and checked against. |
| Not readable | The file is kept but has no text to read: it is empty, a scanned or password-protected PDF, a damaged Word file, an image, or a kind of file that is not read at all. The reason is shown. |
| Could not be processed | The reader failed. **Retry** reads it again. |

A file that is not readable is not lost. The original is kept, you can
download it, and you can cite it by hand as a whole file when you attach
evidence to a claim ([section 6](#6-claims)).

**Source or draft.** A source is evidence. From a source's menu, **Use as
existing draft** marks a file as an earlier draft of your own instead. A draft is
never searched, never used as evidence and never checked against. Drafting uses
the start of it as a sample of your voice, and **Open in the editor as the
article** puts its text into the editor (the text that was there stays in
Versions). **Use as source instead** reverses it. Claims linked to a
source that becomes a draft go back to needing a recheck, unless you resolved
them.

**Replacing, renaming, removing.** **Replace file** adds a new revision and
keeps the earlier ones, which stay readable. A claim whose linked passage is no
longer there as it was goes back to needing a recheck. **Download original**
gives the file back byte for byte. **Remove** deletes the source and its
revisions.

The left panel of the editor lists the sources too, with **Add sources** and
**Paste text**, and you can drop files anywhere on the page. A warning mark beside
a source means it could not be read.

Originals are private to your account and are never shown inline by the
browser. Nothing is sent to a model when you add, read or replace a source.

## 3. The model connection

Drafting, comments and claim checking need a model. Writing, sources, versions
and export do not. Each person adds their own connection under **Settings**,
**Model connection**. There is one per account, and nobody else, an
administrator included, can see or use it.

| API type | Base URL to enter | Key |
|---|---|---|
| OpenAI-compatible (Chat Completions) | Including the version part, as the provider documents it, for example `https://api.example.com/v1`. Do not add `/chat/completions`. | Sent as a bearer token |
| Anthropic (Messages API) | The address without a path, for example `https://api.anthropic.com` | Sent as `x-api-key` |
| Ollama (native API) | The server's address, for example `http://localhost:11434` | Optional; none for a local server |

Give the model name exactly as the endpoint calls it. The key is optional for
endpoints that need none. Enter the key in its own field and never in the URL.

When GroundScribe runs in Docker, `localhost` means the container, not your
machine. To reach a model on the same computer, use the computer's address on
your network, such as `http://192.168.1.20:11434`.

**Test connection** sends a few small requests with fixed text and reports each
capability separately: whether the endpoint is reachable and accepts the key,
whether the model answers, whether it can return structured output, whether it
streams, and whether it lists its models. A connection is usable when the first
three work. A working endpoint takes a few seconds. One that does not answer can
take several minutes to give up. The test saves nothing by itself.

**Save** stores the connection without contacting the endpoint. If you tested
the same settings first, what the test found is stored with it, and the
strongest way of getting structured answers is used from then on. Without a
test, the one that works everywhere is used.

**What is stored.** The name, the API type, the base URL, the model name, the
result of the last test, and the key, encrypted with the installation's secrets
key. The key is never shown again. To change it, type a new one. To keep it,
leave the field empty. **Remove connection** deletes the connection and its test
results.

If a call fails, GroundScribe shows the error and stops. It never tries another
model or provider. More: [models.md](models.md).

## 4. Drafting from pointers

A draft is optional. You can write in an empty page, bring an earlier draft as a
source, or draft from a short brief. Press **Draft** in the editor, or follow
**draft from pointers** on an empty page.

The brief:

| Field | What to put | Limit |
|---|---|---|
| What should the article say? | The points to make, in any order. Rough notes are fine. | 8,000 characters |
| Your own reactions and experiences | Your view, written as yours. The model does not present it as a finding of the sources. Optional. | 8,000 characters |
| Intended reader | Optional. | 500 characters |
| Approximate length | Short (400 to 600 words), medium (900 to 1,200) or long (1,500 to 2,000). The upper figure is a limit the model is told not to pass. | |
| Voice guidance | How it should sound. Optional. | 2,000 characters |

Beside the brief, **Sources to draw on** lists the sources that have been read,
all ticked to start with. Untick any you do not want. Sources still being read or
not readable are greyed out. Your own earlier drafts are listed as writing
examples, used for voice and never as evidence. You can add sources from this
page too. The brief you have typed is kept in the tab until you send it.

**Generate draft** sends the brief and the ticked sources to your model, and
takes you back to the editor, where the draft appears as it is written. **Stop**
cancels it.

**With sources**, the model is told to take every fact, figure, name, date and
result from them and to copy figures exactly. **Without sources**, it writes from
your brief alone and is told to state no figure, date, name or result that you
did not give.

**What `[TODO: ...]` means.** Where the material does not say what the brief
asked for, the draft leaves the point out or puts a marker such as
`[TODO: how many tests ran]` in its place. It is a visible gap for you to fill
or delete, not a fact. Search the article for `TODO` before you publish. The
export option for TODO markers does not remove this bracketed form (see
[section 8](#8-export)).

**When it finishes.** In an empty article the draft goes in at once, and Undo
brings the empty page back. In an article that has text, nothing changes until
you choose **Replace the article**, **Add it below** or **Discard**. A
replacement leaves your earlier text in Versions. If not all source text fitted
the 60,000-character limit, a notice says so. A draft is a starting point; the
claim check ([section 6](#6-claims)) is how you find out what in it the sources
do not say.

If the model fails, the editor says "The draft stopped:" with the reason and
inserts nothing. Details: [drafting.md](drafting.md).

## 5. Writing, autosave and versions

The editor is the product. It never needs a model.

**Formatting.** A block menu (paragraph, headings 1 to 3), **B**, *I*, **Link**
(Ctrl+K), lists, quote and code. Pasting Markdown that is clearly a document
(headings, code fences or several list items) is converted.

**Autosave.** About a second and a half after you stop typing, the text is
saved. The status at the top says where it stands: *Saved, revision 4*,
*Unsaved changes*, *Saving...*, or a problem. If the server cannot be reached,
it says *Not saved. Retrying...* and keeps trying, and **Retry now** tries at
once.

**Versions.** Saving keeps a history. A writing session leaves a version at
least every ten minutes, not one per pause. Ctrl+S (Cmd+S) leaves a version
labelled *Saved by you* at once, and so do inserting a draft and accepting edits.
Open **Versions** to see them all, give one a name, compare it with the current
text, and **Restore** it. Restoring adds a new version holding the old text, so
nothing is deleted and a restore can itself be undone.

**Unsaved text is kept in your browser.** Every change is also copied to the
browser's local storage a fraction of a second later, and the copy is removed
once the server has the text. If a save fails, the tab closes, the computer
stops or your session ends, the text is still there:

- When you open the article again, text that had not been saved is **brought
  back**, with a notice, and saved by the next autosave.
- If the article was changed elsewhere in the meantime, the editor shows the
  saved article and offers **Open my unsaved version**, **Show them** (a list of
  every unsaved copy this browser holds, each with when it was kept and how it
  begins) or **Discard them**.
- If the browser cannot keep a copy, a warning says so: do not close the tab
  until it says Saved.

These copies stay in this browser for this user, are never sent anywhere, and
can be read by anyone using the same browser profile.

**Two tabs, or two devices.** If another tab or device saved a newer version, the
editor says *This article was changed somewhere else* and nothing is overwritten.
Choose **Load the newer version** (your unsaved changes in this tab are
discarded) or **Keep mine** (your text is saved on top and the other version
stays in Versions).

Details: [architecture.md](architecture.md#projects-and-revisions).

## 6. Claims

A **claim** is a factual sentence: a measurement, a count, a date, a result, what
something did or contained. Opinion, interpretation, recommendations, questions,
figurative language, headings and quotations are not claims, and the check
leaves them out. GroundScribe finds the claims by asking your model, marks
them in the article, and keeps what it knows about each in the left panel under
**Factual claims**.

**Checking.** Press **Check now** in the left panel. It needs a model
connection. The model reads the article's text blocks, finds the factual
sentences, and judges each against the passages of your sources that share its
words. With no sources that have been read, the sentences are still found and
marked as unchecked, with the reason "No sources yet. Add a source to check
this."

A check also runs by itself when the text is saved, you have been quiet for 20
seconds, and the tab is visible, at most once every two minutes, and only if you
have a connection, a source that has been read and a claim waiting for a check.
This automatic check re-judges only claims that need it. **It does not find new
sentences.** After you write new text, press **Check now**. Each check is a
model call, which may cost money on a paid endpoint.

A check never blocks typing, saving or export.

**The states.** Each claim is in one of six, with a sentence saying why:

| State | What it means | What it asks of you |
|---|---|---|
| Unchecked | Nothing has compared the sentence with your sources yet. | Check, link evidence yourself, or resolve it. |
| Evidence-linked | Supporting material is linked, by the last check or by you. A link shows where to look. It does not certify the sentence. | Open the passage and read it. |
| Needs rechecking | The sentence or a linked source changed after the last check, or you linked something not yet checked. | Wait for the next check, press **Recheck**, or resolve it. |
| Potentially unsupported | The sources you supplied do not settle it. That is not the same as false. | Link evidence, change or qualify the sentence, or resolve it. |
| Contradicted | A supplied passage seems to say something that cannot hold together with the sentence. Which of the two is right is not decided. | Read both, then fix the sentence, correct the source, or resolve it. |
| Resolved | You decided to keep the sentence as it is. | Nothing. **Reopen** it if you change your mind. |

The counts for each state are listed in the left panel. Selecting a row jumps to
the next claim in that state, in the order of the article. The state shows beside
the sentence as an icon and a label as well as a colour. `F8` and `Shift+F8`
move the cursor to the next or previous marked sentence or comment; `Alt+Enter`
opens the evidence or comment card for the one at the cursor and moves the
keyboard into it, and `Escape` brings it back to the article.

States change by themselves only in the ways listed in
[claims.md](claims.md#when-a-state-changes-by-itself). Editing the sentence, or
changing, removing or turning a linked source into a draft, sends a claim back
to **Needs rechecking**. Saving the article never dismisses a finding.

**Reading the evidence.** Select a marked sentence. The **Evidence** panel shows
the sentence and its state, and each linked passage with its file, revision and
location, the words that were verified marked in it, and whether it
**Supports**, **Contradicts** or was **Linked by you, not checked**. The link
**Open the original** beside it takes you to the passage in the source. A history
below lists what happened to the claim, oldest first.

**Linking evidence yourself.** Press **Attach evidence**, search your sources
for a passage, choose it and press **Attach and recheck**. The link stays yours:
a check never removes it. The model then looks at the passage you chose, and the
result may still be a finding. A claim holds at most ten links. For a file that
could not be read as text, choose the whole file and say what it shows in the
note. **Remove link** takes one away.

**Resolving a finding.** If you want a sentence to stay as written, press **Keep
as written and resolve** and give the reason: the source is wrong or out of
date, you have evidence you cannot add as a source, it is your interpretation, or
something else (which needs a note). The finding is marked Resolved, with your
note, and stays in the history. It opens again if the sentence or a linked
passage changes. If a sentence should not have been treated as a claim at all,
press **Not a factual claim**; the same words are not proposed again.

**What the check guarantees, and what it does not.** Nothing the model says is
recorded unless it holds up in code: a quoted passage must be in the source
exactly, and every figure in a claim judged supported must appear as a number in
that passage. The check still sees only the sources you supplied, finds
passages by words rather than meaning, and can be wrong in either direction.
Treat a finding as a reason to look, and the absence of one as no proof. The
limits are in [claims.md](claims.md#how-checking-works).

**What is sent.** To find sentences, the article's text blocks, in groups. To
judge them, each claim with up to eight passages of your sources, each cut to its
first 2,000 characters. Sources marked as drafts, files that could not be read,
other projects and other users' work are never sent.

## 7. Comments and proposed edits

A comment is an instruction for the model about a piece of text: "make this
shorter", "say what the figure is for".

**Adding a comment.** Select text in the article and press **Comment on
selection** (Ctrl+Alt+M, Cmd+Alt+M on a Mac). Write what should change, up to
2,000 characters, and press **Add comment** (Ctrl+Enter also does). The text is
marked and the comment appears in the **Comments** tab, numbered, as *Pending*.
An article holds up to 200 comments. You can edit or delete a comment that is
still pending.

**Fixing them.** Each pending comment has **Fix this**. Tick comments and press
**Fix selected**, or press **Fix all pending**, for up to 50 in one run. What
you typed is saved first, and you can keep editing while the model works. **Stop**
cancels the run; edits already written stay. One run at a time is allowed for an
article.

Comments on overlapping text are answered together, with one edit for the
combined passage. Comments that do not overlap are answered separately.

**What is sent** for each group: your numbered instructions, the passage, the
article as Markdown with the passage marked (the whole article when it is up to
24,000 characters, otherwise the nearest blocks and the headings of the rest),
and up to twelve passages of your sources, first those already linked to claims
in the passage, then the best matches. A passage over 12,000 characters is not
rewritten in one go: the comment says so, and you comment on a shorter piece.

**Reading a proposal.** Nothing in the article changes yet. Each proposal is
drawn in place: the text it would replace is struck through and the replacement
is shown after it, with **Accept** and **Reject** beside it. The comment's card
in the panel shows the model's note, a *Proposed* label, and the same buttons
with **Retry**. Selecting a card shows its place in the article.

The model is told to rewrite only the passage, keep facts and figures, and add
no fact, example, quotation or source that is not in the passage, the article,
your instructions or your sources. When it needs one it does not have, it does
the rest and says what is missing in its note.

**The unverified-figures warning.** If a replacement contains a number that is
not in the passage, your instructions or the source passages shown, the card
says *Contains figures that are not in your sources or the original text* and
lists them. The number is not removed. Check it before you accept.

**Deciding.**

| Action | Effect |
|---|---|
| **Accept** | The text is replaced and a version is saved. The comment becomes *Applied*, and claims whose text changed are checked again. |
| **Reject** | The proposal is dropped and the comment goes back to *Pending*. |
| **Retry** | Asks again for this comment. |
| **Accept all** and **Reject all** | The same for every proposal in the panel. |
| **Undo** and **Undo all** | Take an accepted edit out of the article again, and the comment is *Proposed* again. This works while the edited text has not changed since; otherwise use Undo in the toolbar. |
| **Done** | Removes an applied comment from the list. |

Changing the words of a comment drops the proposals waiting for it and makes it
pending again. Once an edit has been accepted, add a new comment instead of
changing the old one.

**Suggestions outside your selection.** The model may notice that a rewrite
makes a change necessary elsewhere, such as a figure repeated in another
paragraph. Up to three such suggestions per group are listed under **Outside your
selections**, each with its reason. They are never applied unless you accept
them, and **Ignore** drops them. A suggestion whose quoted words cannot be found
exactly once is dropped without a word.

**Stale proposals.** If you change the text under a proposal while it is being
written, or after, it is marked *Needs your decision* and is not placed. Choose
**Fix again on the current text**, or **Dismiss**.

**When a comment fails.** The card says why, for example the model proposed no
change, or the commented text is no longer in the saved article, and offers
**Try again**. If the endpoint fails, the run stops with "The edits stopped:" and
the reason.

Details: [comments.md](comments.md).

## 8. Export

**Export** makes a Markdown file of the saved article, with no model call, no
score and no approval step. If this browser holds text that was not saved, a
notice says so. Download it with **Download .md** or copy it with
**Copy Markdown** (over plain HTTP, the browser may only select the text and ask
you to press the copy shortcut). A preview shows exactly what the file holds.

| Option | Effect |
|---|---|
| Evidence annotations: Leave out | Clean prose only. Highlights, claim states and comments stay in GroundScribe. |
| Evidence annotations: Add as footnotes | Each evidence-linked claim gets a footnote naming the source file, revision and location. |
| Visible TODO markers | When unticked, lines that begin with `TODO:` are left out. |

Claim states and comments are never written to the file. The option for TODO
markers applies to lines that begin with `TODO:`; the `[TODO: ...]` that a draft
contains is ordinary text, and is exported as `\[TODO: ...\]`. Resolve those in
the editor first.

If any claims are contradicted, unsupported or need rechecking, the page lists
the counts under **Open items in this revision**, with a link back to the
editor. It is for your information. Export is never blocked.

Markdown cannot keep empty paragraphs or a line break at the very end of a
paragraph, so those are left out. The mapping is in
[document-format.md](document-format.md#markdown).

## Your account

- **Password.** Settings, Password. At least 12 characters. Changing it signs
  your other browsers out.
- **Sessions.** Settings, Sessions lists where you are signed in and lets you end
  any of them.
- **Locked out.** After five failed sign-ins for a name, that name is paused for
  15 minutes. If the only administrator has lost their password, see
  [recovery](accounts.md#recovery-when-no-administrator-can-sign-in).
- **Other people.** An administrator creates accounts under **Accounts** and
  hands each person a one-time setup link. The administrator can disable an
  account, and issue a new link when one is lost, but cannot open anyone's
  projects.
