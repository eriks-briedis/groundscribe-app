# Tables from sources

A writer can put a table in the article by choosing it from a source: which
rows, which columns, in which order. The values are **copied**, and the table
remembers where they came from, so that when the source is replaced the writer
is told the table is out of date and can update it in one step. **No model is
involved anywhere in this**: reading a source's tables, building the table,
telling whether it is out of date and updating it are plain code, and what is put
in a cell is what the source says.

The node is described in [document-format.md](document-format.md#tables), the
routes in [api.md](api.md#tables-of-the-article), and how a source's tables are
read in [sources.md](sources.md#tables-in-sources). This page is for people who
write with tables and for contributors.

## What a writer chooses

Only choosing. The writer picks and arranges what is in the source:

- **the table**, when the source has several (each pipe table of a Markdown
  source is one, named for the heading above it, and two under one heading are `Results`
  and `Results (2)`; a CSV or TSV file is one);
- **the columns**, and their order, and a new name for each header;
- **the rows**: all of them, a range, ticked ones, or the rows whose value in a column
  contains some words (resolved to a list of rows when the table is inserted, not kept
  as a query);
- **one sort**, by one column, ascending or descending.

Nothing is computed: no group, sum, average, count or pivot, and numbers are
copied as the source writes them, never reformatted. A value from a pipe table in a
Markdown source is its raw Markdown, kept as characters: `**12**` arrives as `**12**` and
`[x](https://example.com)` as that text, not as bold or a link; a writer who wants the formatting
applies it in the cell. A table holds at most 12
columns and 100 data rows; one that would hold more cannot be inserted, and the
dialog says so in words.

A table may also be made by hand (an empty one, or by editing a copied one), and
a cell may be edited whatever the table came from.

## The link

A table built from a source keeps an `origin` in the document: the source, the
source's revision it was copied from, which table of the source, and the column
names and row numbers it took. The source's revisions are all kept with their text,
so the table can always be compared with the revision it was copied from.

A table keeps its `origin` when its article is copied: the copy is a new article of the same
project, which has the same sources, so the link still holds.

Where it stands is worked out when asked (`GET /projects/{id}/articles/{article_id}/tables`), from the
saved article and from the sources. Nothing about it is stored, and nothing is ever
updated by itself.

| State | Means |
|---|---|
| `current` | Every chosen cell has in the source's newest revision that was read the value it was copied as, or has none there and had none in the revision it was copied from either |
| `out_of_date` | At least one chosen cell has another value there than in the revision it was copied from, which includes a cell whose row or column has gone from the source since |
| `source_removed` | The source is not one of the project's any longer |

**Out of date.** Each chosen cell is the value at (row number, column name). It is
compared between the revision the table was copied from and the newest revision of
the source whose text was read; a revision that could not be read is skipped, since
there is nothing in it to compare. A change anywhere else in the source, a row added
at the end, a column not chosen, does not make the table out of date. Rows are found by their
number, so a row inserted above a chosen one in the source moves the values under
it: the cells then differ and the table is out of date, which is true. A row or
column that has gone since the table was copied has its cells reported as stale with
no new value. After **Update from source** the table counts as copied from the
newest revision, in which that row or column is gone and was not there to copy, so
the table is `current` again and is not out of date for good. Whether a chosen row or
column is missing from the newest revision is told separately, in `missing_rows` and
`missing_columns`, and does not decide the state: it is information, and there is
nothing to update such a table with. The web app says so under the table and in the
Evidence tab (*Some rows or columns this table took are gone from the source. The
table keeps what it has.*) without a button.

**Changed by hand.** A cell whose text is not the value it was copied as. Only the
cell text is compared, not the formatting. Header cells are the writer's to rename
and are never compared. A table changed by hand is still `current` or `out_of_date`
by what the source says.

**Update from source** (`GET /projects/{id}/articles/{article_id}/tables/{table_id}/fresh`) answers the
values of the table's chosen rows and columns in the newest revision that was read,
and that revision's ordinal. The web app replaces the cells in the editor, as one
undoable change, and sets the table's `origin.sourceRevision` to that ordinal. Cells
the writer edited by hand are replaced too, and the writer is told so before. A
value for a row or column the source no longer has is `null`, and that cell is left
as it is. The dialog that asks first says "the table already says what the source says" only
when no row or column is gone; otherwise it says that the cells the source still has already
say what it says, and that the rows or columns that are gone stay as they are.

Only the saved article counts: a table that is in the editor but not yet saved is
not listed, and the web app asks again after each save.

## In the web app

**Choosing.** The Sources screen offers **Insert as table** for a source that has a table
(one button for each pipe table of a Markdown source), and the editor's **Table** menu
offers **From a source...** and an empty table of three rows and three columns. Both open one
dialog: the source and the table, the columns (ticked, moved up or down among the ticked
ones, with a heading each that may be renamed), the rows (all, a range of the source's row
numbers, rows ticked, or those with some words in a column), one sort, and a preview of
what the table will be. A column that is cleared of its heading has the source's name again.
A sort is of numbers when every value in the column is a number. The table is read a page of
500 rows at a time, so that a source far larger than a table can be chosen from; **Insert
table** waits until it is all read. If a page cannot be read, or the source is replaced while the
pages are read, the dialog says so with **Try again**, and **Insert table** stays off. **Rows I
tick** has a **Find rows** box that lists only the rows with the words in any cell (whatever their
case), so that a row deep in a large file can be ticked; what was ticked stays ticked. A column
that is moved says where it went, and the keyboard stays on its buttons. When the choice has no column, no row, more than 12
columns or more than 100 rows, the dialog says which in a sentence and keeps **Insert table**
off.

**Where it goes.** From the editor, after the block the cursor is in (in place of it when it
is an empty paragraph); a table that ends the article is followed by an empty paragraph. From
Sources, at the end of the saved article, before the empty paragraph that a new article ends
with, and the editor opens at it; if the article was changed elsewhere meanwhile nothing is
saved and the dialog says so.

**Editing.** The first row is the header. Tab and Shift+Tab move between cells (at the first
and the last cell they leave the table), Enter moves down the column, and Shift+Enter makes
no line break: a cell is one line. Backspace and Delete never join two cells; over several
cells they empty what is selected in each; cutting such a selection does the same after copying
it, and typing over it empties each cell and types in the first. What is pasted into a cell is
read as its text (text with no block around it, as a word copied from a web page is, included).
A table pasted at the top level of the article becomes a table of the right shape (the first
row its header, short rows filled up, a caption or column group left out), and one pasted into
a list or a quotation, or too large, becomes a line of text for each row; a table of one cell is
the text of the cell. Copying part of a table puts text on the clipboard, a line for each row,
since the selection does not say which column its first cell was in: only a selection from the
first cell to the last is a table, and text copied inside one cell pastes as that text. A change that would leave a table in a shape the server
refuses does not happen. Adding a row or column ends the link and deleting one takes its entry
out of it, as [document-format.md](document-format.md#tables) says; **Table** menu items that end the
link say so, and so does the line under a linked table.

**The link in the article.** Under a linked table, a line says *From results.csv, rows 2 to
11.* (*row 4* for one row, and how many rows when they are not one run), and
the name is a link to the source: for a CSV or TSV file at the first row of the revision the
table was copied from, for a Markdown source at its start, since the rows of a pipe table count
within the table and not in the file. When the source has changed the line is followed by
*The source has changed.* and **Update from source**. A cell is marked as changed by hand where
it is, found by the source's row number and column name, so a row or column taken out and not
saved yet does not move the marks. A cell that was changed by hand is
marked at its left edge and says, pointed at, what the source has there; a table that is not
saved yet has the line but no state and no marks, since the server reads only the saved
article, and the web app asks again after each save and when a source was read again. The
**Evidence** tab lists the tables made from sources, each with its state and buttons to show
it and to update it.

**Update from source** reads the values (`fresh`), says how many cells change and how many of
those were edited by hand, and does nothing until the writer agrees. Then it puts the value in
each cell whose text is another (found by the row number and column name of the link, so a row
taken out since leaves the others as they are), keeps a comment that covered the whole of a
cell's text on the new text, sets `origin.sourceRevision` and is one step for Undo. Formatting
inside a changed cell goes with its text.

**What the other parts do with a table.** Block ids: a table and each cell has one, kept through
edits and given anew to the copy of a pasted table. A comment on text in a cell is anchored like
any other. A proposed edit or a revision is never placed in a table, and a revision whose table
reads the same as the article's leaves the article's own table in place, link and comments
included. Versions compare the cells like text blocks; restoring one brings its tables back
as they were. The word count includes the cells and the title is never taken from one. Markdown
export writes a pipe table, and import reads one (see [document-format.md](document-format.md#tables-in-markdown)).

## Limits

| What | Limit |
|---|---|
| Columns of a table | 12 |
| Data rows of a table | 100 |
| Rows of a page of a source's table | 500 at most per request |

The rows of a source are limited as the source is ([sources.md](sources.md#limits)).

## What the models see, and what they cannot do

A table is shown to every model job as a **pipe table**, whole, in the Markdown of
the article. Models read tables and never change them:

| Job | Does with a table |
|---|---|
| Revising the article for notes | Shows it in the article, asks the model to leave it exactly as it is, and refuses a revision whose tables are not the article's, cell for cell (spacing and alignment excepted), or that adds one: "The model changed a table of the article, or added one, and tables are changed by hand. Try again." |
| Editing for comments | Shows it once in the article around a passage. A comment on text in a cell, or on text that runs through a table, is not sent and says "The commented text is in a table, which the model does not change. Change the table by hand." A suggestion for another place never quotes a cell: a quote found only in a cell is dropped |
| Reviewing | Shows it in the article. A note may quote text inside one cell and is then placed on that cell; a review makes no edit |
| Drafting | Reads no article, so it never sees one; the tables of a source are text of the source like the rest |

**What a model writes is read without tables.** A pipe table in the Markdown of a draft, or in
the replacement of an edit the model proposed, is not turned into a table when it is put in the
article: it stays visible text in a paragraph, as it was before tables existed, and the check of
claims reads it. Models read tables and never write them. The Markdown of the writer (a paste, a
file imported as the article) is read with tables, and so is a revision of the whole article,
whose own tables are kept as they are (see above: a revision that changes or adds one is
refused by the server). The web app's parser has this as an option, `readTables`.

**The claim check does not read cells.** A table holds values, not sentences, so
the check looks for assertions in paragraphs and headings only, and a `claim` mark
cannot be put on text in a cell. A number in a table is therefore never checked against
a source by the check, and the writer should know that a table is copied, not verified.
Comments can be left on cell text, and the table is part of the word count.

## Code

| Where | Does |
|---|---|
| `document/schema.py`, `validation.py` | The nodes, and the rules of *What the server accepts* |
| `document/markdown.py` | `table_markdown`, and tables inside `document_markdown` |
| `sources/pipe_tables.py` | Finding the pipe tables in Markdown text |
| `sources/tables.py` | A revision's tables: columns, rows, values, the rule that names columns |
| `sources/table_links.py` | The link state and the fresh values, computed from the saved article and the revisions' text |
| `api/routes/sources.py`, `api/routes/tables.py` | The routes |
| `editing/`, `revising/`, `checking/detection.py` | What each job does with a table |
| `frontend/src/editor/schema/table.ts` | The nodes of a table, written for the format and not taken from a package |
| `frontend/src/editor/plugins/tableEditing.ts`, `tableClipboard.ts`, `tableView.ts` | How a table is edited and kept valid, how a copy and a paste are fitted, and the line and marks of a linked table |
| `frontend/src/editor/tableCommands.ts`, `tableModel.ts`, `tableDocument.ts` | Adding and deleting rows and columns, updating from a source, and building a table's document form |
| `frontend/src/screens/tables/` | The dialog that builds a table from a source, and the rule that turns its choices into rows (`tablePlan.ts`) |
| `frontend/src/screens/editor/tables/` | How linked tables stand, the question before an update, and the list in the Evidence tab |
