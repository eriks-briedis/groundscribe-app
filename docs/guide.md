# User guide

This guide is for the people who write in GroundScribe. It follows the order
of a normal piece of work: a project with its articles and sources, a model connection, a first
draft, writing, checking claims, comments, an editorial review and export. For each task it says
what happens and what, if anything, is sent to your model.

For setting GroundScribe up, see [installation.md](installation.md). For how
accounts and sign-in work, see [accounts.md](accounts.md). Each section links to
the page that has the detail.

## What is sent to the model

A model is called in six situations: testing the connection, drafting,
checking claims, fixing comments, revising the whole article and reviewing it as an editor would. You press a button for each, except that
the claim check can also run by itself after a pause ([section 6](#6-claims)). Everything
goes to the endpoint of **your** connection and to no other. Nothing is sent
while you type, save or export.

| What you do | What is sent to your endpoint | What is never sent |
|---|---|---|
| Projects, articles, sources, writing, versions, export, accounts | Nothing | |
| Test the connection | A few small requests with fixed text, and your key | Anything from your projects |
| Draft | The brief you typed; the text of the sources you ticked (all of it up to 60,000 characters, else the passages that match your brief best); optionally the start of your own earlier drafts, up to 6,000 characters, as a sample of your voice | The article as it is now, your other articles and projects, other people's work |
| Check claims | The article's text blocks, to find factual sentences; each claim with up to eight passages of your sources, to judge it | Anything that is not a text block, sources marked as drafts, files that could not be read, other articles, other projects |
| Fix comments | For each group of comments: your instructions, the commented passage, the article as Markdown (up to 24,000 characters), and up to twelve source passages | Other articles, other projects, other people's work |
| Revise the article | Your notes on the whole article; the article as last saved, as Markdown (up to 40,000 characters); the text of your sources (up to 60,000 characters, else the passages that match your notes and article best) | Your earlier drafts, other articles, other projects, other people's work |
| Review the article | The article as last saved, as Markdown (up to 60,000 characters); your line for the editor; from the second round on, what the editor noted in the last three rounds and what you did about each note | The text and names of your sources, what the claim check found, your earlier drafts, other articles, other projects, other people's work |

What is sent goes to whoever runs the endpoint. If it is a hosted service, that
service sees it. A model on your own machine or network keeps it there.

Your key is sent only in the header the provider documents, and is never
returned by the application, written to a log or shown again after you save
it. The server keeps a record of each model call, its request and reply, in its
data directory, with anything shaped like a credential removed. They are
shown under Model calls ([section 10](#10-model-calls)), belong to your account
alone, and are kept until you delete them.

Details: [models.md](models.md#what-is-sent-and-when),
[drafting.md](drafting.md#what-is-sent-to-the-model),
[claims.md](claims.md#how-checking-works),
[comments.md](comments.md#what-is-sent-to-the-model) and
[review.md](review.md#what-is-sent-to-the-model).

## Moving around

The bar at the top shows the project you are in, as a link to the project's
page, with its screens: **Articles** (the project's page), **Sources** and, once you are
in an article, **Editor**. In an article the bar also shows the article's title (in the editor you can click it to rename the article), and **Switch article**, a menu of the project's articles
with **New article** at its end. The editor's own bar has **Draft**, **Review article**,
**Versions** and **Export**. **Settings** (model connection, password, sessions, access keys, model calls) is at the top
right of the pages that have no buttons of their own in that corner. The editor has saving, undo and
its buttons there, and the model calls, and the Sources page when you came from an article, have **Back to editor**, so from them
the logo leads to Projects and **Settings** is one click further; on a narrower window the **More**
menu has it. Settings lists **Accounts** last, for administrators. The theme switch beside it changes between light and
dark; until you press it the page follows your system, and the **More** menu offers System, Light and Dark.

**The left and right panels.** In the editor the panel on the left lists your
claims by state, your sources and where checking stands. The button at its top,
**Collapse claims and sources**, folds it into a thin strip that gives the
article the room; the same button opens it again. The strip still shows how many
claims are contradicted, potentially unsupported or waiting for a check, so a
problem is not hidden by folding the panel away. The panel on the right, with the
evidence, the comments and the editor's review, folds the same way with **Collapse evidence and
comments**. Its strip has a button for the evidence, one for the comments and one
for the review, the last two with their number, and each opens the panel on that tab. While it is folded, a
click or the cursor in the article leaves it folded; choosing a state in the left
panel, or Alt+Enter on a claim or on a comment that is not beside the text,
opens it. The browser remembers your choice for each panel, for all articles and projects. On
a window without room for the right panel as a column, the evidence and comments
open in a dialog and there is nothing to fold.

The foot of the left panel has **Model calls**, which opens what this article
asked a model for ([section 10](#10-model-calls)); on a narrow window or a phone it is
in the **More** menu.

**On a phone.** The header is one row with a **More** menu that leads to the same
places, with the page you are on marked, and the project's articles to switch to. The editor's menu also has **Add
sources**, **Paste text**, **Comments**, **Claims and sources**, **Review** and
**Review article**: the panels open as sheets over the article, because there is
no room for them beside it. The formatting bar scrolls sideways, its buttons are the size of a
fingertip, and the page itself never scrolls sideways. Comments and notes work
in the Comments sheet, the editor's notes in the Review sheet, and the review of a
revision fills the screen. On a window between a phone and a desktop the left panel
stays, and the comments, the editor's review and the evidence open in a dialog; the
menu has **Review** and **Review article** there too.

## 1. Projects and articles

A project holds **sources** and the **articles** that draw on them. Each article has
its own text, versions, findings, comments, review and drafts. The sources are the
project's: every article can use all of them, and none has to. An article that rests
on some of its project's sources is as it should be. A project is private to your
account: no other user, an administrator included, can open it.

- **Create** a project with **New project** on the Projects page. It opens in the
  editor of its first article, an empty page, and needs no model. Dropping files on
  the Projects page starts a project with those files as its sources.
- **The Projects page** shows each project with how many articles and sources it
  has. Opening one leads to its page.
- **The project's page** has the project's name, which you click to rename, then
  **Articles** and **Sources**. Each article is listed with its title, when it was
  last changed, its word count and, where there is something to say, its open
  comments and the claims that need attention. **New article** adds an empty one,
  and each article has **Open**, **Rename**, **Duplicate** and **Delete**. **Sources**
  says how many there are, leads to the Sources page and has **Add sources**. A
  project with no article says *No articles yet.*
- **Names.** An article's title follows its first heading until you rename the
  article. A project you start with **New project** is called *Untitled* until its
  first article has a title, and then takes it: the project's name follows the title of its
  first (oldest) article. If that article is deleted, the name follows the oldest one left,
  and stays as it was when none is left. Renaming the project ends this for good: the name is
  then yours. A project made with a name of its own, by the API or an assistant, has that name
  from the start.
- **Duplicate** makes a new article titled with the old one's title and *(copy)*,
  holding the text as it is now. Its versions, comments and claims are not copied.
- **Delete** an article removes it with its versions, claims and comments. The
  project's sources stay, and a project may be left with no article. Deleting a
  project removes all its articles and its sources. Neither can be undone.

Nothing is sent to a model by any of this.

## 2. Sources

A source is a file, or text you paste, that the project's articles can draw on: notes,
a report, a table of results, an earlier draft. All of a project's articles see all of
its sources, and an article does not have to use them all. Open **Sources** in a project,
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
the start of it as a sample of your voice, and **Open in the editor as an
article** puts its text into an article: the only one the project has (when that
one has text, it asks first and also offers **New article instead**), one you
choose (**Which article?**) when it has several, or a new one when it has none (the
text an article had stays in its Versions). **Use as source instead** reverses it. Claims linked to a
source that becomes a draft go back to needing a recheck, unless you resolved
them.

**Replacing, renaming, removing.** **Replace file** adds a new revision and
keeps the earlier ones, which stay readable. A claim whose linked passage is no
longer there as it was goes back to needing a recheck, in every article of the
project. **Download original** gives the file back byte for byte. **Remove** deletes
the source and its revisions. If articles rest on the source, the confirmation says
*Used by:* and lists them, and that their claims will need rechecking. An article rests on a
source when a claim marked in it has a link to a passage of the source, or when a table of it was
copied from the source; the confirmation reads this from the articles as last saved when you
press **Remove**, which takes a moment (*Checking which articles use it…*). A source no article
uses is removed without that line.

The left panel of the editor lists the sources too, with **Add sources** and
**Paste text**, and you can drop files anywhere on the page. A warning mark beside
a source means it could not be read.

When sources are added, **Open editor** at the foot of the Sources page goes on to the editor of the
project's only article. With several articles it goes to the one you came from, and when no
article is known it says **Open the project** and leads to the project's page, as it does when
the project has none. If you came from an article, **Back to editor** at the top right of the Sources
page returns to it.

Originals are private to your account and are never shown inline by the
browser. Nothing is sent to a model when you add, read or replace a source.

### Adding sources from an assistant

A coding assistant that can read the files on your computer can add them to a
project for you. It signs in with an **access key**, not with your password.

1. Open **Settings**, then **Access keys**. Type a name that says where the key
   will be used, and press **Make key**.
2. Copy the key. **It is shown once.** The page also shows the address to give
   the assistant and a configuration you can paste into a client.
3. Tell the assistant which files to add and to which project. The
   assistant is told to show you what will be added, which sources are new and
   which changed, before it adds anything.

Sources added this way are shown with where they came from. Open one with
**Read** and the line above its text says **From** where the original lives,
and, when the assistant gave them, its revision, its author and when it was
recorded. This is plain text: GroundScribe never opens it.

A key lets the assistant list your projects, read their sources, make a project
and add or update sources. It cannot read or change an article, a claim or a
comment, cannot delete anything and does not work anywhere else in the web app.
It does not stop when you change your password: press **Revoke** beside it in
Settings, Access keys, when you no longer want it to work. How to connect a
client, and what the assistant can do, is in [mcp.md](mcp.md).

## 3. The model connection

Drafting, comments, revisions of the whole article, the editorial review and
claim checking need a model. Writing, sources, versions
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
**draft from pointers** on an empty page. A draft is written for one article, the one
you pressed it in; where Sources starts a draft, it asks which article first when the
project has several.

The brief:

| Field | What to put | Limit |
|---|---|---|
| What should the article say? | The points to make, in any order. Rough notes are fine. | 8,000 characters |
| Your own reactions and experiences | Your view, written as yours. The model does not present it as a finding of the sources. Optional. | 8,000 characters |
| Intended reader | Optional. | 500 characters |
| Approximate length | Short (400 to 600 words), medium (900 to 1,200) or long (1,500 to 2,000). The upper figure is a limit the model is told not to pass. | |
| Voice guidance | How it should sound. Optional. | 2,000 characters |

Beside the brief, **Sources to draw on** lists the project's sources that have been read,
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
[section 9](#9-export)).

**When it finishes.** In an empty article the draft goes in at once, and Undo
brings the empty page back. In an article that has text, nothing changes until
you choose **Replace the article**, **Add it below** or **Discard**. A
replacement leaves your earlier text in Versions. A draft is a starting point; the
claim check ([section 6](#6-claims)) is how you find out what in it the sources
do not say.

If the model fails, the editor says "The draft stopped:" with the reason and
inserts nothing. Details: [drafting.md](drafting.md).

## 5. Writing, autosave and versions

The editor is the product. It never needs a model.

**Formatting.** A block menu (paragraph, headings 1 to 3), **B**, *I*, **Link**
(Ctrl+K), lists, quote, code and **Table**. Pasting Markdown that is clearly a document
(headings, code fences, several list items or a table) is converted.

**Tables.** **Table** in the formatting bar puts an empty table of three rows and three
columns after the paragraph the cursor is in, or builds one from a source
([below](#tables-from-a-source)). With the cursor in a table the same menu adds a row
above or below, adds a column left or right, deletes the row or the column, aligns the
column left, centre or right, and deletes the table. The first row is the header. Tab and
Shift+Tab move between cells, Enter moves down the column, and a cell is a single line
of text that can be bold, italic, code or a link. A table stands on its own, not inside a
list or a quotation, and holds up to 12 columns and 100 rows below the header. What is
pasted into a cell becomes its text, and a table pasted into a list becomes lines of text. Copying
part of a table copies text, a line for each row; only a selection from its first cell to its last
copies a table.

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

These copies are kept for each article, stay in this browser for this user, are never sent anywhere, and
can be read by anyone using the same browser profile. Copies kept before a project could
hold several articles are found as before: they are offered for the article that project
became.

**Two tabs, or two devices.** If another tab or device saved a newer version, the
editor says *This article was changed somewhere else* and nothing is overwritten.
Choose **Load the newer version** (your unsaved changes in this tab are
discarded) or **Keep mine** (your text is saved on top and the other version
stays in Versions).

Details: [architecture.md](architecture.md#projects-articles-and-revisions).

### Tables from a source

A table of the article can be copied from a table in a source: a CSV or TSV file, or a
pipe table in a Markdown file or pasted text. Nothing is computed. You choose, and the
values are copied as the source writes them. No model is involved.

**Building one.** On **Sources**, read a source that has a table and press **Insert as
table** (each pipe table of a Markdown source has its own button). In the editor, press
**Table**, then **From a source...**. The same dialog opens, with the table in a preview
that changes as you choose:

- **Columns.** Tick the ones you want, move a column up or down among them, and change the
  heading each one has in the table. A file with more than 12 columns starts with none ticked.
- **Rows.** All of them, a range of row numbers, rows you tick, or the rows that have some
  words in a column (capital letters do not matter). This is worked out when you insert the
  table; it is not kept as a search.
- **Sort.** By one of the columns in the table, smallest first or largest first. When every
  value in the column is a number they are sorted as numbers.

In **Rows I tick**, **Find rows** lists only the rows with some words in any cell, so a row
deep in a large file can be ticked; what you ticked stays ticked. A pipe table in a Markdown
source gives the cells as written, so `**12**` arrives as those characters, not as bold.

A table holds up to 12 columns and 100 rows, and the dialog says so in words and keeps
**Insert table** off while the choice is larger. The limit is on the table, not on the
source: from 40 columns and 20,000 rows you can take 3 columns and the rows 500 to 560.
From the editor the table goes after the paragraph the cursor is in. From Sources it goes at
the end of an article, and the editor opens at it. With several articles in the project,
Sources asks which one first (a small list of the articles, ending in **New article**); with one it
does not ask, and a project with none gets a new one.

**The link.** Under the table a line says where it is from: *From results.csv, rows 2 to 11.*
The name opens the source (for a CSV or TSV file at the first row). Deleting a row or a
column of the table keeps the link. Adding a row or column ends it, since the source has
nothing to put there, and the line goes. A cell you edit stays as you wrote it, and is
marked at its left edge; pointing at it says what the source has there.

**When the source changes.** After you replace the file, the table says *The source has
changed.* with **Update from source**, and the **Evidence** tab lists it under *Tables from
sources* with the state *Current*, *Out of date* or *Source removed*. Nothing changes by
itself. **Update from source** asks first and says how many cells change and how many of
them you edited by hand (those edits are replaced). It is one step, and Undo takes it
back. A row or column that is gone from the source stays as it is, and the table is *Current*
again after the update; a line under it and in the **Evidence** tab says that some of the rows
or columns it took are gone from the source, with no button, since there is nothing to update
it with.

The check of claims does not read the cells of a table, so a number in a table is copied,
not verified. Details and limits are in [tables.md](tables.md).

## 6. Claims

A **claim** is a factual sentence: a measurement, a count, a date, a result, what
something did or contained. Opinion, interpretation, recommendations, questions,
figurative language, headings and quotations are not claims, and the check
leaves them out. GroundScribe finds the claims by asking your model, marks
them in the article, and keeps what it knows about each in the left panel under
**Factual claims**. The check reads paragraphs and headings, not the cells of a table: a
number in a table is copied from its source, not checked against it.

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

**The recheck bar.** When claims are waiting for a check, a bar floats over the
bottom of the article and says why: that some claims have not been checked yet,
that the article changed since the last check, or that claims need rechecking.
**Check now** on it does what the button in the left panel does, and **Dismiss**
hides it until the claims waiting change. A sentence a check read as opinion or
interpretation stays *Unchecked* but is not waiting: it counts again, and is
checked again, only after you change it. While a check runs the bar says
*Checking...* and how far it is, and when the check ends it says how it went (for
example *Checked. 1 contradicted, 2 linked.*) for a few seconds. Without a model
connection it says so, with a link to Settings. The bar never takes the keyboard
focus away from the article.

**The states.** Each claim is in one of six, with a sentence saying why:

| State | What it means | What it asks of you |
|---|---|---|
| Unchecked | Nothing has compared the sentence with your sources: it was never checked, or a check read it as opinion or interpretation, which has nothing to compare. | Check, link evidence yourself, or resolve it. |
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
other articles, other projects and other users' work are never sent.

## 7. Comments and proposed edits

A comment is an instruction for the model about a piece of text: "make this
shorter", "say what the figure is for". A **note on the whole article** is the
same kind of instruction about the article as a whole: its structure, its voice,
its style. Comments are answered by proposed edits to the passage; notes are
answered by one revision of the whole article.

**Adding a comment.** Select text in the article (in a table cell too: the comment is on the
cell's text). On a window wide enough for the
panel beside the article, a small comment button comes up beside the selection;
on a narrower window it is just above the selection, and on a phone at the right
edge of the page on the line the selection starts. Press it, or press **Comment
on selection** in the formatting bar (Ctrl+Alt+M, Cmd+Alt+M on a Mac). A box opens
where the button was, with the text area ready. Write what should change, up to
2,000 characters, and press **Add comment** (Ctrl+Enter also does). **Cancel** or
Escape gives it up and puts the cursor and the selection back in the article. The
selected text stays highlighted while you write. On a narrow window or a phone the
box is the top of the **Comments** sheet instead. The text is marked and the
comment is numbered and *Pending*. An article holds up to 200 comments. You can
edit or delete a comment that is still pending.

**Comments beside the text.** Where the work area is wide enough for the sheet
and a 280 pixel column (about 1,000 pixels of work area, which is a window of about 1,600
pixels with the left panel open, or 1,400 with it folded), each comment stands in
a column to the right of the article, level with the start of its text, in the
order of the article, never on top of another. A card that is not selected shows
two lines of the instruction and its state. Select a card, or click the marked
text in the article, and the card opens with everything the panel's card has (the
model's note, **Accept**, **Reject**, **Fix this**, **Edit**, **Delete**) and its
text is outlined in the article; the other cards move round it. **Alt+Enter** on
marked text selects its card and moves the keyboard to it. The **Comments** tab
lists the same comments and stays in step with the column: selecting in one
selects in the other. On a narrower window there is no column, and a click on
marked text opens the panel or the sheet as it always did.

**Fixing them.** Each pending comment has **Fix this**. Tick comments and press
**Fix selected**, or press **Fix all pending**, for up to 50 in one run. What
you typed is saved first, and you can keep editing while the model works. **Stop**
cancels the run; edits already written stay. One run at a time is allowed for an
article. Notes on the whole article are never part of this: they are revised, not
fixed.

Comments on overlapping text are answered together, with one edit for the
combined passage. Comments that do not overlap are answered separately.

**Tables.** A table is shown to the model as a pipe table, so that it can read it, and the
model never changes one. A comment on text in a table cell is not sent: its card says
*By hand*, gives the sentence "The commented text is in a table, which the model does not
change. Change the table by hand.", and offers **Edit** and **Delete** only. A revision of
the whole article that would change a table is refused, and the review never changes the article at all.

**What is sent** for each group: your numbered instructions, the passage, the
article as Markdown with the passage marked (the whole article when it is up to
24,000 characters, otherwise the nearest blocks and the headings of the rest),
and up to twelve passages of your sources, first those already linked to claims
in the passage, then the best matches. A passage over 12,000 characters is not
rewritten in one go: the comment says so, and you comment on a shorter piece.

**Reading a proposal.** Nothing in the article changes yet. Each proposal is
drawn in place: the text it would replace is struck through and the replacement
is shown after it, with **Accept** and **Reject** beside it. The comment's card
in the panel or the column shows the model's note, a *Proposed* label, and the
same buttons with **Retry**. Selecting a card shows its place in the article.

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

### Notes on the whole article

Open the **Comments** tab (or the Comments sheet on a phone). Its first section,
**Whole article**, holds the notes. Press **Add a note on the whole article**,
write what should change, for example "Lead with the failure, not the setup. Cut
the second section in half.", and press **Add note** (Ctrl+Enter also does). A
note has no place in the text, so it is not numbered and nothing marks it in the
article; each note shows its state, *Pending*, *Revision ready* or *Applied*, and
can be edited or deleted. The tab's count is the comments and the notes together.

**Revising.** **Revise the article (2 notes)** answers every pending note in one
revision. What you typed is saved first. The model is sent your notes, the article
as last saved and your sources (see the table at the top), and writes the whole
article again. While it works the section shows *Revising the article...*, about
how many words have arrived, the text itself if you open it, and **Stop**. You can
keep writing, and the page can be reloaded: the run is picked up again. Nothing in
the article changes. While a revision, a draft, a review or a run of edits is being written
**Fix this**, **Fix selected**, **Fix all pending**, **Draft** and **Review article** wait, and **Revise
the article** waits while edits, a draft or a review are being written.

If the revision fails, the section says why and offers **Try again**; the notes
stay pending. A revision that changes nothing is not offered: the model's note is
shown instead. An article over 40,000 characters is not revised in one go.

**Reviewing.** When the revision is ready, a banner over the article says so and
the section offers **Review the revision**. The review is a dialog, or the whole
screen on a phone. It shows the notes the revision answers, the model's own note
on what it did or could not do, how many paragraphs change (for example *2
paragraphs rewritten, 1 added, 3 moved, 4 unchanged*), and the article as it
would read: struck text for what goes, marked text for what comes in, *Moved* on a
paragraph that only changed place, and long stretches of unchanged paragraphs
folded away with a way to open them. It warns when the revision contains figures
that are in neither your article, your notes nor your sources, when you have
changed the article since the revision was written, and how many of your comments are on paragraphs that it rewrites and so
will be removed. **Close** keeps the revision waiting.

**Using it.** The revision is used entirely or not at all. **Use the revision**
saves your article, keeps the text it replaces as the version **Before revision**
in Versions, and replaces the article in one step. Paragraphs that read exactly
the same, in place or moved, stay your own: their claim links and comments stay
with them. Everything else is the revision's. The notes become *Applied*; **Done**
removes one. A banner says *The article was revised* and has **Undo**, which takes
the whole revision back in one step. It is there until you type something else or
reload the page; after that the earlier text is in the version **Before
revision**. The claims are then checked again. If the server cannot be told that
you used the revision, the article keeps the new text, the banner says *Not saved*
and **Try again** sends it again.

**Discarding.** **Discard** drops the revision. The notes go back to *Pending*.
Changing or deleting a note that a waiting revision answers discards it too, since
it answers words that no longer stand.

Details: [comments.md](comments.md#notes-on-the-whole-article).

## 8. Editorial review

When you have finished, you can hand the article to your model as to an editor.
Press **Review article** in the editor's bar, give it one line if you like (for
example "For engineers. Be strict about length."; the line is kept for the next
review) and press **Start review**. It needs a model connection and an article with
text, and it waits while a draft, a revision or a run of edits is being written.
What you typed is saved first, and you can keep writing while the editor reads.

**What the editor does.** It reads the article as writing: structure and order,
the line of the argument, the opening and the ending, clarity, language, style and
tone, length, what a reader needs and does not find, what could be cut, and whether
the article agrees with itself. It does not judge whether your statements are true
or supported, and it never asks for evidence or sources: that is what the claim
check ([section 6](#6-claims)) is for, and the editor is not told what the check
found.

**What is sent.** The article as last saved, as Markdown, and your line. From the
second round on, also what the editor noted in the last three rounds and what you
did about each note (that you decided against it, changed the text for it, took it
up and have not changed the text yet, took it up and removed it, or left it
undecided). The sources and the results of the claim check are not sent. Nothing
changes in the article. If the article is longer than 60,000 characters it is not
reviewed, and the review says so.

**Rounds.** Each review is a round (*Round 1*, *Round 2*), and the newest ten are
kept. On a later round the editor is asked not to raise again what you decided
against, nor what you changed, and not to look for new small things: when what had
to be settled is settled, it says *Ready to publish.* Ticking **Start over, without
the earlier rounds** in the form tells it nothing of the rounds; the new review is
round 1 and replaces the earlier ones once it is done (a review that fails changes
nothing).

**What comes back.** The **Review** tab (the Review sheet on a window without
room for it) gives a verdict as a sentence (*Ready to publish.*, *Nearly ready: a
few things to settle first.* or *Not ready yet.*) about the writing, a summary and up to 30 notes,
the most important first. Each note has a label (Structure, Clarity, Language,
Style, Missing or Cut), the passage it is about, and what to change and why. Press
the passage to see it in the article. If you have saved the article since, the
tab says *The article has changed since this review.* The editor weighs every
note. The open notes are in **To settle before publishing**, the ones publication
should wait for, and **Optional**, polish the article can be published without; a
*Ready to publish.* verdict has no note of the first kind, and then says that the
notes below are optional. The tab counts only the notes to settle before publishing.

**Deciding.** **Accept** makes a comment of the note, marked on its passage in the
article, which then works like any comment: **Fix this** answers it with a proposed
edit ([section 7](#7-comments-and-proposed-edits)). Accepting never changes the
text. **Adjust** lets you change the words, and **Save** accepts the note with them.
**Discard** sets the note aside. **Accept all** accepts every open note; a note whose
passage is no longer in the article is left open, and offers **Keep as a note on
the whole article** or **Discard**. Decided notes fold into one line (*3 accepted, 2
discarded*) where each has **Undo**. **Review again** asks for the next round; you decide only
about the notes of the latest round, and the comments you made stay.

Details: [review.md](review.md).

## 9. Export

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

A table is written as a pipe table: a header row, a delimiter row that holds the
alignments, and a row for each row of the table, with a pipe in a cell written `\|`. Which
source it was copied from is not written.

If any claims are contradicted, unsupported or need rechecking, the page lists
the counts under **Open items in this revision**, with a link back to the
editor. It is for your information. Export is never blocked.

Markdown cannot keep empty paragraphs or a line break at the very end of a
paragraph, so those are left out. The mapping is in
[document-format.md](document-format.md#markdown).

## 10. Model calls

Every time GroundScribe asks a model for something (a draft, a claim check, a fix for
comments, a revision of the article, a review, a test of the connection) it keeps what it
asked, what the model answered and what that cost. **Model calls** shows it: in the
left panel of the editor for the project, kept to the article you are in, and under Settings, **Model calls**, for
everything you have done, including work that belongs to no project and projects you
have deleted. Only you can read them.

The project's list shows the work of all its articles, with the article's title on
each row, and a filter above the list keeps it to one article (the address keeps the
choice, as `?article=`, which the pages under the list keep). Work that belongs to no article has no title there:
a connection test, and the work of an article that has since been deleted. Reading a source asks
no model and so is not listed. **Back to editor** leads to the article the list is
kept to, and **Back to the project** when it is not. If the titles cannot be read the list says that
it is kept to one article, with **Show all articles**; articles of the same title are told apart by when each
was changed.

- **The list** has a row for each piece of work: what it was (*Draft*, *Claim check*,
  *Fix comments*, *Revise article*, *Review*, *Connection test*), when, how long it
  took, how many calls it made and how many of those failed, the tokens in and out,
  and how it ended. **Load more** shows older ones.
- **Show model calls** beside a draft, a claim check, a fix, a revision or a review
  opens the list for that one run. A claim check that had nothing to judge asks no
  model and has none, and work from before this was kept is not linked. A review
  from an earlier visit has no link: find it in the list.
- **An operation** shows its calls in order. A call that was made because an earlier
  one failed is under it, with the reason in words: the network failed, the
  endpoint asked to slow down, it returned an error, or the answer did not fit and
  the model was asked again.
- **A call** shows the model, the connection, the prompt template and its version,
  the tokens, the time, and how it ended. The **request** is shown as the messages
  the model was sent, in order, with the output schema, the settings and the
  template variables behind buttons; the **response** is the text the model wrote
  and, where it was asked for data, the data read from it. Each block has **Copy**,
  and the request and the text have **Raw JSON**, which shows the value as it was
  stored. Long text scrolls inside its own box. A payload over 2 MB is cut, and says
  so.
- **Secrets are removed before anything is stored.** A marker such as
  `[REDACTED:api_key]` stands where one was, and the page says so. Your article, your
  sources and your comments are part of what was sent, and so are shown.
- **Delete traces** on a project's model calls page (all its articles', so only on the list that is
  not kept to one article or one run), or **Delete all traces** under Settings,
  removes them after asking. It never touches an article, a source, a claim or a
  comment, and work that is still running keeps its record until it ends. Nothing
  deletes them otherwise.

Details: [traces.md](traces.md).

## Your account

- **Password.** Settings, Password. At least 12 characters. Changing it signs
  your other browsers out.
- **Sessions.** Settings, Sessions lists where you are signed in and lets you end
  any of them.
- **Access keys.** Settings, Access keys makes and revokes the keys programs use
  to add sources, see [Adding sources from an assistant](#adding-sources-from-an-assistant).
  Changing your password does not revoke them.
- **Locked out.** After five failed sign-ins for a name, that name is paused for
  15 minutes. If the only administrator has lost their password, see
  [recovery](accounts.md#recovery-when-no-administrator-can-sign-in).
- **Other people.** An administrator creates accounts under Settings, **Accounts**, and
  hands each person a one-time setup link. The administrator can disable an
  account, and issue a new link when one is lost, but cannot open anyone's
  projects.
