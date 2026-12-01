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
  source is one; a CSV or TSV file is one);
- **the columns**, and their order, and a new name for each header;
- **the rows**: all of them, a range, ticked ones, or the rows whose value in a column
  contains some words (resolved to a list of rows when the table is inserted, not kept
  as a query);
- **one sort**, by one column, ascending or descending.

Nothing is computed: no group, sum, average, count or pivot, and numbers are
copied as the source writes them, never reformatted. A table holds at most 12
columns and 100 data rows; one that would hold more cannot be inserted, and the
dialog says so in words.

A table may also be made by hand (an empty one, or by editing a copied one), and
a cell may be edited whatever the table came from.

## The link

A table built from a source keeps an `origin` in the document: the source, the
source's revision it was copied from, which table of the source, and the column
names and row numbers it took. The source's revisions are all kept with their text,
so the table can always be compared with the revision it was copied from.

Where it stands is worked out when asked (`GET /projects/{id}/tables`), from the
saved article and from the sources. Nothing about it is stored, and nothing is ever
updated by itself.

| State | Means |
|---|---|
| `current` | Every chosen cell has in the source's newest revision that was read the value it was copied as |
| `out_of_date` | At least one chosen cell has another value there, or its row or column is gone from the source |
| `source_removed` | The source is not one of the project's any longer |

**Out of date.** Each chosen cell is the value at (row number, column name). It is
compared between the revision the table was copied from and the newest revision of
the source whose text was read; a revision that could not be read is skipped, since
there is nothing in it to compare. A change anywhere else in the source, a row added
at the end, a column not chosen, does not make the table out of date. Rows are found by their
number, so a row inserted above a chosen one in the source moves the values under
it: the cells then differ and the table is out of date, which is true. A row or
column that is gone has its cells reported as stale with no new value, and is
listed in `missing_rows` or `missing_columns`.

**Changed by hand.** A cell whose text is not the value it was copied as. Only the
cell text is compared, not the formatting. Header cells are the writer's to rename
and are never compared. A table changed by hand is still `current` or `out_of_date`
by what the source says.

**Update from source** (`GET /projects/{id}/tables/{table_id}/fresh`) answers the
values of the table's chosen rows and columns in the newest revision that was read,
and that revision's ordinal. The web app replaces the cells in the editor, as one
undoable change, and sets the table's `origin.sourceRevision` to that ordinal. Cells
the writer edited by hand are replaced too, and the writer is told so before. A
value for a row or column the source no longer has is `null`, and that cell is left
as it is.

Only the saved article counts: a table that is in the editor but not yet saved is
not listed, and the web app asks again after each save.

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
