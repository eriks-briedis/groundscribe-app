# Sources

A source is a file, or text pasted in, that a writer supplies for the articles of a
project: notes, a document, a file of results. GroundScribe keeps the original exactly
as it came, reads the text out of it with plain code, and remembers where each
passage came from, so that a passage can later be shown in its place. **No model
is involved in reading a source.**

A source belongs to a project, and every article of the project can draw on all of its
sources ([below](#sources-and-articles)).

This page is for people who use sources and for contributors who add a format.
The routes are in [api.md](api.md#sources); how the pieces fit is in
[architecture.md](architecture.md#sources).

## What can be added

| Format | Extensions | How the text is split | How a passage is addressed |
|---|---|---|---|
| Markdown | `.md`, `.markdown`, and pasted text | At blank lines. A fenced code block (``` or `~~~`, closed by a matching fence) is one passage even if it holds blank lines. A `#` heading is a passage of its own; the others are told apart as list (every line is an item beginning `- `, `* `, `+ ` or `1. `), quote (every line begins `>`) or paragraph | Lines: first and last, counted from 1 |
| Plain text | `.txt`, `.text`, `.log`, `.rst`, `.json`, `.yaml`, `.yml`, `.toml`, `.py`, `.js`, `.ts`, `.sql`, `.sh` | At blank lines; fenced blocks as above; everything else is a paragraph | Lines |
| Table | `.csv`, `.tsv` | The header is row 0; each data row is a passage, quoted line breaks included | Row number and the header's column names |
| PDF | `.pdf` | Page by page; on a page, at blank lines (a page with none is one passage) | Page and paragraph on it, counted from 1 |
| Word | `.docx` | Paragraph by paragraph, in order. A heading is written as Markdown (`## Failures`), a list item as `- item`, and each table row as its cells joined by ` | `; a merged cell counts once and a table inside a cell is read with it. Text inserted with changes tracked is read and text deleted with changes tracked is not; links, fields and content controls are read as the text they show. Text boxes, headers, footers and footnotes are not read | Paragraph, counted from 1 |

The extension chooses how a file is read and the bytes then confirm it: a `.pdf`
must start with `%PDF-`, a `.docx` must be a zip that holds `word/document.xml`
and the parts that say where it is (a file missing them is "damaged or
incomplete"), and text must be UTF-8 (a byte order mark is accepted) or UTF-16 with a byte
order mark. Line endings in text are read as `\n`.

A table's delimiter is the one of comma, semicolon and tab that splits its first
line into the most columns; a tie goes to the usual one for the extension.

## When a file cannot be read

A revision has one of four states:

| Status | Meaning |
|---|---|
| `processing` | Stored, and waiting to be read. It takes seconds; the web app follows the job |
| `ready` | Its text is read and can be opened, searched and checked against |
| `unreadable` | The file is kept but has no text to read. `status_detail` says why |
| `failed` | The reader broke on this file, or the job that reads it gave up on every attempt. The fault is logged, never the file's content |

A file is `unreadable` when it is empty or only whitespace, is not the kind of
file its extension says (including a PDF that needs a password, a PDF with no
text because it is a scan, a Word file that is damaged or incomplete, and text
that is not text), is a table with a
quoted field that is never closed, is too long, has too many passages, takes
too long to read, would unpack to too much, or is a kind that is not read at
all (images, spreadsheets, anything unknown). **The original is kept in every case and can
be downloaded byte for byte**, and the revision can be cited by hand. `retry`
reads an `unreadable` or `failed` revision again, and also one that still says
`processing` after its job has ended or disappeared.

A file can also be read only in part and still be `ready`: `status_detail` then
says what was left out.

## Tables in sources

A writer can build a table of the article from the rows and columns of a table in a
source ([tables.md](tables.md)). Which sources have tables, and how they are read, is
a rule of the reader and not of the model:

| Source | Its tables |
|---|---|
| `.csv`, `.tsv` | One: the file. Its label is the source's name |
| Markdown (`.md`, `.markdown`, pasted text) | Each pipe table, in the order they stand. Its label is the nearest heading above it (`#` headings only), else `Table N`; when labels repeat (two tables under one heading) the later ones get ` (2)`, ` (3)` after them, the first number that is free |
| Anything else (plain text, PDF, Word) | None. A table in a Word file is read as lines of text, as above |

A table is looked for in the text of a revision that was read, so it is as readable
for an earlier revision as for the newest one. The routes offer those of the newest
revision of a source that was read ([api.md](api.md#sources)).

**Pipe tables.** A header row, a delimiter row with as many cells as the header (each
`---` with an optional colon at either end), and the rows below it. A pipe at the
start and at the end of a line is optional, a cell is the text between two pipes without
the spaces around it, and `\|` is a `|` in a cell (a pipe with a backslash right before it stays in its cell, however many backslashes come before that one, which is how the web app reads pasted Markdown and how an exported table is written; GFM would end the cell at `a\\|b`). The table ends at the first line
without a pipe. It may follow a line of text without a blank line, but a table inside
a fenced code block, a quotation, a list item or an indented code block is not one. A row shorter than the header is filled up
with empty cells, and a longer one is cut to the header's width.

**Rows.** A CSV's rows are numbered as its passages are: the header is row 0, and the
first data row is row 1; a blank line is not a row. The rows of a pipe table are
numbered the same way within it. Cells beyond the header's width are not part of
the table.

**Values.** A value is the text of a cell with each line break read as a space and
the spaces at either end taken off. Nothing else is changed: numbers, dates and
formatting are as the source has them, and a Markdown cell keeps its Markdown as text: a
cell written `**12**` or `[x](https://example.com)` is copied into the article's table as
those characters, not as bold or a link, and a CSV value is never read as Markdown either.

**Columns.** Columns are addressed by name, so each name must be one, and the names
are made distinct before anything sees them: an empty name is `Column N`, N being the
column's place counted from 1; and a name an earlier column already has gets ` (2)`, ` (3)`
and so on after it, the first number that is free. `a,,a,a` has the columns `a`,
`Column 2`, `a (2)` and `a (3)`. A table's link to its source names its columns this
way, so when the header of a replaced file changes, a column of the old name is gone.

## Sources and articles

A project has one set of sources and any number of articles. Each article sees every
source of its project and uses what it needs: a source that an article does not use
is nothing to be told about, and no article is expected to contain them all. A source
is added once and does not have to be uploaded again for the next article.

- **Drafting and revising** choose the text they send from all the project's sources,
  exactly as for a project with one article.
- **Replacing a file or removing a source** marks the claims that rest on it as needing
  a recheck, in every article of the project, and a table copied from it says that its
  source changed or is gone ([tables.md](tables.md#the-link)). Nothing is held back
  because articles rest on the source: the request is never refused for that.
- **Which articles rest on a source** is told with the source (`used_by` in
  [`GET /projects/{project_id}/sources`](api.md#sources), as `[{id, title}]`, the article
  saved last first): an article rests on it when a claim marked in its text is linked to a
  passage of the source, or one of its tables was copied from it. The web app lists them
  before it removes a source.
- **Deleting an article** removes its versions, claims, comments and reviews and leaves
  the sources as they are.

## Where a source came from

A source brought by a program, such as a coding assistant ([mcp.md](mcp.md)),
says where the original lives and which version this is. That is kept and shown,
so that a writer can find the original again and a later import can tell the
same source from a new one:

| Field | Kept on | What it is | Length |
|---|---|---|---|
| `origin` | the source | Where the original lives, as the importer states it: a file path relative to its repository, a URL or a record reference. It is also how the **same source is recognised** on a later import | 1,000 |
| `origin_revision` | the revision | A commit, a record revision or a version label | 200 |
| `origin_author` | the revision | Who wrote or said it | 200 |
| `origin_recorded_at` | the revision | When it was written or recorded | an ISO 8601 date or time, kept in UTC |

A revision also shows `content_hash`, the SHA-256 of its original, which is how
an import tells a changed file from an unchanged one.

On the Sources screen, **Read** shows them above the text of a source that has
an origin: **From** the origin, and when they are set the revision label, the
author and when it was recorded, for the revision that is open. The origin is
shown as plain text, never as a link. A source added in the web app has none of
these: they are null, and nothing is shown. Nothing here is
ever used as a path or fetched: they are text, treated like a name, with control
characters removed.

An import of an origin that a source already has adds a new revision of that
source when the content changed, and does nothing when it did not. The source
keeps the name it has, and a writer's rename is not undone. Without an origin the
title is all there is to go on, and it recognises only a source that has no origin
either: a source that came from somewhere is never overwritten because a title
happens to match.

## Limits

| What | Limit |
|---|---|
| A file | 25 MB |
| Pasted text | 2,000,000 characters |
| Sources in a project | 200 |
| Extracted text | 5,000,000 characters, cut between two passages |
| Table rows | The first 20,000 are read |
| PDF pages | The first 2,000 are read |
| Passages in a revision | 50,000. A file with more is `unreadable`: "The file has too many rows or paragraphs to be used as a source (more than 50,000)." |
| Time to read a file | 120 seconds. A reader that is still working then stops, and the file is `unreadable`: "The file took too long to read." The reader checks the time between pages, rows, paragraphs and blocks |
| A Word file | 100 MB unpacked, and no part may unpack to more than 200 times its size |

## What is kept, and who sees it

- The original is stored unchanged and is never shown inline: downloads are
  always attachments of type `application/octet-stream`.
- Sources are private to the project's owner. Another user, an administrator
  included, is told "No such source." The file's name is only displayed (with
  any directory part and control characters removed); it never builds a path.
- **Replacing a file keeps the earlier revision**: its original, its text and its
  passages stay readable under their own revision number. A later check can
  therefore name the exact revision it assessed, and `changes` says which
  passages of a revision are new since the one before.
- Deleting a source deletes its revisions and passages.
- A program that imports sources can read the names, origins and text of a user's
  sources with the user's access key, and no one else's ([mcp.md](mcp.md)).
- A source's role is `source` (evidence) or `draft` (an existing draft the writer
  brought, which is never searched or used as evidence). It can be changed at
  any time.

## Adding a format

A format is one module in `backend/src/groundscribe/sources/extract/` and one
line in `formats.py`.

1. **Write the extractor**: a function from `bytes` to an
   `Extraction(text, segments, locator_kind, note=None)`
   (`extract/result.py`). Each `ExtractedSegment(kind, text, char_start,
   char_end, locator)` must satisfy

   ```python
   text[segment.char_start : segment.char_end] == segment.text
   ```

   with offsets that are Python string indexes, end excluded, in increasing
   order. The `locator` is one of `{"line_start", "line_end"}`, `{"page",
   "paragraph"?}`, `{"paragraph"}` or `{"row", "columns"}`; a new kind of
   locator also needs a `LocatorKind`, a locator model in
   `api/source_schemas.py`, and a row in the table above.
2. **Confirm the bytes are what the name says**, and refuse with
   `Unreadable("<a sentence for the person>")` if they are not. Anything else
   the extractor raises is recorded as `failed`, so a refusal that the file
   explains must be an `Unreadable`.
3. **Say what was left out**, if the file is read in part, in `note`. Take the
   cap as a parameter whose default is the constant in `limits.py`, so a test
   can use a small one.
4. **Register the extension** in `formats.py`: its `Format`, its media type and
   its reader.
5. **Do the work in code that cannot call a model, and that holds no database
   session.** The extraction job runs it in a thread with no transaction open.
6. **Stop when time is up.** A thread cannot be killed, so take a `Deadline`
   (`extract/deadline.py`) and call `deadline.check()` between pages, rows or
   blocks, as the other readers do. It raises `Unreadable("The file took too long
   to read.")`.

Tests belong in `backend/tests/test_sources_extract_<format>.py`, in the style of
the others: the exact locators of a file small enough to read in the test, files
built in the test (not binary fixtures), the files that must be refused, the
caps, and `assert_located(extraction)` from `source_helpers.py` on every
extraction, which checks the rule above for every segment.
