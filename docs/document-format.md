# Document format

An article is stored as one JSON document: the editor's ProseMirror tree,
unchanged. This page describes that JSON so it can be read without the editor,
in any language. The schema lives in `frontend/src/editor/schema/`; the
Markdown conversion in `frontend/src/editor/markdown/`. The server writes the
Markdown of a single text block, of part of one, of a table, and of the whole
article, for what it sends a model and stores as a proposed edit
(`groundscribe.document.markdown`, see [comments.md](comments.md)); it never
exports a document for the writer.

## Shape

Every node is an object with a `type`. Depending on the type it has `attrs`,
`content` (child nodes, in order) or, for text, `text` and optional `marks`.
Absent `content` means no children.

```json
{
  "type": "doc",
  "content": [
    { "type": "heading", "attrs": { "id": "k3v9x0a1bq", "level": 1 },
      "content": [{ "type": "text", "text": "Notes on a failed retrieval eval" }] },
    { "type": "paragraph", "attrs": { "id": "p7m2c4d8zt" },
      "content": [
        { "type": "text", "text": "We moved the suite. " },
        { "type": "text", "text": "6 of 10 tests passed",
          "marks": [{ "type": "claim", "attrs": { "claimId": "c-17" } }] },
        { "type": "text", "text": "." }
      ] }
  ]
}
```

The title of an article is its first level-1 heading. That is a convention;
the schema does not treat it specially.

### Nodes

| `type` | `attrs` | `content` | Notes |
|---|---|---|---|
| `doc` | none | one or more blocks | The root. An empty article is one empty paragraph. |
| `paragraph` | `id` | text and `hardBreak` | |
| `heading` | `id`, `level` (1, 2 or 3) | text only | One line: no hard breaks. |
| `codeBlock` | `id`, `language` (string or `null`) | text only | Line ends are `\n` inside the text. Text carries no formatting marks, but may carry annotation marks. |
| `blockquote` | none | one or more blocks | |
| `bulletList` | none | one or more `listItem` | |
| `orderedList` | `start` (integer, default 1) | one or more `listItem` | |
| `listItem` | none | a `paragraph`, then any blocks | Nested lists are blocks inside an item. |
| `horizontalRule` | none | none | |
| `table` | `id`, `align`, `origin` | one or more `tableRow` | Top level only, see *Tables*. |
| `tableRow` | none | one or more `tableHeader` (the first row) or `tableCell` (every other row) | |
| `tableHeader` | `id` | `text` only | A cell of the header row. Holds inline text directly, no paragraph. |
| `tableCell` | `id` | `text` only | A cell of any other row. |
| `hardBreak` | none | none | Inline; a line break inside a paragraph. |
| `text` | none | `text` (never empty), `marks` | Inline. |

"Blocks" are `paragraph`, `heading`, `codeBlock`, `blockquote`, `bulletList`,
`orderedList` and `horizontalRule`, and, at the top level of the document only,
`table`.

### Marks

A text node's `marks` is a list; all marks combine freely, and adjacent text
nodes always differ in their marks.

| `type` | `attrs` | Notes |
|---|---|---|
| `bold` | none | |
| `italic` | none | |
| `code` | none | Inline code. |
| `link` | `href` | Only `http:`, `https:` and `mailto:` addresses without whitespace or control characters (see *Links*). Rendered with `rel="noopener noreferrer nofollow"`. |
| `claim` | `claimId` | Annotation, see below. At most one claim on any text. |
| `comment` | `commentId` | Annotation. Several comments may cover the same text. |

Within one text node the marks are listed in the order of this table. The text of a table
cell takes every mark but `claim`.

### Links

An `href` is refused if it contains a space, tab, vertical tab, form feed, line
feed, carriage return, U+00A0, U+1680, U+2000 to U+200A, U+2028, U+2029,
U+202F, U+205F, U+3000 or U+FEFF (what JavaScript's `\s` matches), or any C0 or
C1 control character (U+0000 to U+001F and U+007F to U+009F), or if it does not
start with `http://`, `https://` or `mailto:` in any letter case.

The rule is applied wherever a link can enter a document, by the editor and by
the server alike:

- **Loading JSON** (`documentFromJSON`, the editor's `initialDocument` and
  `setDocument`): a `link` mark whose `href` is not allowed, or is not a
  string, is dropped. Its text stays, with its other marks. The rest of the
  document loads; this is the one case where loading changes a document
  instead of refusing it.
- **Pasted or dropped HTML**: an `<a>` with any other address is read as
  plain text.
- **Typing an address** in the editor: a bare domain becomes `https://…`, an
  address with `@` and no `/` becomes `mailto:…`, anything else is refused.
- **Markdown**: see *Unsupported input*.

In the editor a click on a link places the caret. Ctrl-click (Cmd-click on
macOS) opens it in a new tab, as does "Open link" in the link form; both
open it with `noopener` and `noreferrer`.

### Tables

A table is a header row, then zero or more data rows, as in the example. It has
no merged cells, no widths and nothing inside a cell but inline text.

```json
{ "type": "table",
  "attrs": {
    "id": "t4k9x0a1bq",
    "align": ["left", null, "right"],
    "origin": { "sourceId": "2f6c…", "sourceRevision": 2, "table": 0,
                "columns": ["Suite", "Passed", "Notes"], "rows": [2, 5] } },
  "content": [
    { "type": "tableRow", "content": [
      { "type": "tableHeader", "attrs": { "id": "h1x0c9v7aa" },
        "content": [{ "type": "text", "text": "Suite" }] }, … ] },
    { "type": "tableRow", "content": [
      { "type": "tableCell", "attrs": { "id": "c8d2m5q1zz" },
        "content": [{ "type": "text", "text": "retrieval-v2" }] }, … ] }
  ] }
```

- **Shape.** Exactly one header row, first, then 0 to 100 data rows; every row has
  the same number of cells, 1 to 12. A cell with no text has no `content`.
- **Where.** A table stands at the top level of the document. It cannot be
  inside a quotation or a list item.
- **A cell is a text block.** It has an `id` like a paragraph's, its plain text is
  its text nodes, and comments on text inside it are anchored by that id and
  UTF-16 offsets as in any block. Its text may carry `bold`, `italic`, `code`,
  `link` and `comment` marks; it cannot carry a `claim`, and it has no hard break.
- **`align`** has one entry per column: `"left"`, `"center"`, `"right"` or `null`
  (the reader's default). It may be left out, which means `null` for every column.
- **`origin`** is `null` (or left out) for a table made by hand, and for a table
  built from a source it says where its values were copied from:
  `sourceId` (the source), `sourceRevision` (the `ordinal` of the source's revision, from 1),
  `table` (0 for a CSV or TSV file; the place of the pipe table among those of a
  Markdown source, from 0), `columns` (the source's column names, one for each
  column of the table, in the table's order) and `rows` (the source's row
  numbers, one for each data row, in the table's order; the header is row 0, so
  the first data row is 1). A header cell may be renamed by the writer;
  `origin.columns` keeps the source's names. The text of each cell is a copy:
  nothing changes in the table when the source does. How a source's tables, row
  numbers and column names are read is in [tables.md](tables.md) and
  [sources.md](sources.md).
- A table whose rows or columns are added or removed by hand has an `origin` of
  the same length as the table, or none: the web app removes the entries of a
  deleted row or column and sets `origin` to `null` when one is added.

### Block ids

The node types that hold text (`paragraph`, `heading`, `codeBlock`,
`tableHeader` and `tableCell`) each carry an `id`, and so does a `table`: ten
characters from `a-z0-9`, random, unique in the document.

- An id is assigned when the block is created and kept through every edit to
  the block, including a change of type (paragraph to heading).
- When a split or a paste would leave two blocks with one id, the block that
  holds the start of the original block's text keeps it and the other gets a
  new one. Splitting a paragraph in the middle therefore leaves the id on the
  first half. Pressing Enter at the **start** of a paragraph leaves the id on
  the paragraph that still has the text, and the new empty paragraph above it
  gets the new id, so anchors and annotations stay with their text.
- A block id in pasted or dropped content is kept only if this editor put it
  on the clipboard itself (see *Paste rule*); otherwise the block gets a new
  id.
- A document loaded without ids (or with duplicates) is given ids on load.

Lists, list items, quotations, rules and table rows have no id. A new row or column
gets new ids for its cells; an `id` of a cell kept through an edit stays with it.

## What the server accepts

The server stores a document only if it fits this page exactly
(`groundscribe.document.validate`). It refuses, with a sentence a writer can
read that ends with the place in parentheses, for example "The article contains
a link that cannot be saved: an address must start with http://, https:// or
mailto: and have no spaces or control characters (doc.content[3].content[0]).":

- a node or mark type not listed above, or one where it may not appear;
- an attribute that is missing, unknown or of the wrong type (`language` and
  `start` may be left out; they then mean `null` and 1);
- a text block, cell or table without an `id`, an `id` of another shape, or one used twice;
- a table that is not at the top level, has no rows, has a first row that is not
  its only header row, has rows of different widths, has more than 12 columns or
  more than 100 data rows below its header, has an `align` that does not name each
  column with `left`, `center`, `right` or `null`, or an `origin` that is not
  exactly `sourceId`, `sourceRevision` (a whole number from 1), `table` (a whole
  number from 0), `columns` (one text for each column) and `rows` (one whole number
  from 1 for each data row);
- a hard break, a block or a `claim` mark in a table cell;
- a mark repeated on one piece of text (several `comment` marks with
  different ids are fine);
- a link to anything but `http:`, `https:` or `mailto:`, or one that breaks
  the rule under *Links*;
- half of a surrogate pair in any text;
- more than 2 MB as JSON, or nodes nested more than 100 levels deep.

The order of marks within a text node is kept as sent, not checked.

`backend/tests/fixtures/documents/` holds documents next to the blocks,
annotations, title and Markdown a reader must find in them (`expected.markdown`
is what the web app's exporter writes for the document, which the backend's
`document_markdown` must write too). The same fixture files are read by the
backend tests and by a web test (`frontend/src/editor/fixtures.test.ts`).

## Annotations

A claim or a comment is a mark that carries **only an id**. What the id means
(a claim's state and evidence, a comment's text and status) is stored outside
the document, keyed by that id. Nothing about state is ever written into the
document, so a finished check or a status change does not alter it.

Consequences:

- An annotation moves with its text through cut, paste and drag, and survives
  formatting. Formatting may split it over several text nodes, and it may run
  over several blocks; it is still one annotation.
- Annotations are not inclusive: text typed directly before or after one is
  not part of it. Text typed inside one is.
- An id in the document with no record outside it is inert. A claim without a
  known state is shown as *unchecked*; a comment mark whose comment is not
  listed is not shown at all.

**Paste rule.** An id identifies one annotation in one place, so pasted and
dropped content keeps an id only when both of these hold:

1. **The editor handed the id out itself.** Each editor remembers the claim,
   comment and block ids in everything it has put on the clipboard (copy,
   cut, or the start of a drag) since it was opened. Content carrying any
   other id, whether from another application, a web page, or HTML written
   to look like the editor's own (`data-claim-id`, `data-comment-id`,
   `data-block-id`, `data-pm-slice`), keeps its text and formatting and loses
   those ids. A consequence: annotations do not survive a paste into another
   tab, or after the page was reloaded.
2. **The id is not still in the document elsewhere.** A copy pasted while the
   original is in the document arrives without that mark. When the id is no
   longer in the document (the text was cut, so this is a move), the mark is
   kept. Text the paste is about to replace does not count as "elsewhere".

Dragging text to another place in the editor is a move and keeps its marks. A
drag that copies (Ctrl held at the drop; Alt on macOS) follows the copy rule:
the original keeps the annotation and the copy arrives without it. What
counts is the key at the moment of the drop, not when the drag began.

### Reading annotations from a document

To list annotations, walk the text blocks in document order and, inside each,
its inline children with a running offset (see *Plain text of a block*). For
each `claim` or `comment` mark on a child, the piece `[offset, offset + length)`
belongs to that annotation. Join the pieces of one annotation:

- `text`: the text of all its pieces, concatenated in document order;
- `blockId`, `start`, `end`: the block and range of its **first unbroken
  piece** (pieces that touch within the first block are one piece).

`extractAnnotations` in `frontend/src/editor/anchors.ts` is the reference
implementation and returns `{ id, kind, blockId, start, end, text }`.

## Anchors

Anything that points at text from outside the document uses an anchor:

```ts
interface Anchor {
  blockId: string; // the id of a paragraph, heading, code block or table cell
  start: number;   // offsets in that block's plain text
  end: number;
  quote: string;   // the text between them when the anchor was made
}
```

### Plain text of a block

Concatenate the block's children in order: a `text` node contributes its
`text`, a `hardBreak` contributes one `\n`. Marks contribute nothing. A table cell
is a text block: its plain text is its text nodes. The text blocks of a document
are listed in document order, so the cells of a table come after the text before it,
row by row and left to right, and before the text after it.

Offsets count **UTF-16 code units**, as JavaScript strings do. A reader in a
language that counts code points (Python) or bytes (Go, Rust) must convert:
characters outside the Basic Multilingual Plane count as two.

A range that spans several blocks is anchored by its part in the **first
block in which it covers text**. A selection that starts at the very end of
one paragraph and runs into the next is anchored in the next; empty blocks
at the start of a range are skipped. A range that covers no text at all (a
caret, or only empty blocks) is an empty anchor (`start == end`, `quote` empty)
in its first block.

### Staleness rule

An anchor **resolves** against a document when:

1. a text block with `blockId` exists, and
2. its plain text between `start` and `end` equals `quote`; or, failing that,
   `quote` is not empty and occurs **exactly once** in the block's plain text,
   in which case the anchor resolves to that occurrence (the text moved within
   its block).

Otherwise it is **stale**: `block-missing` when the block is gone,
`text-changed` in every other case. A stale anchor is never applied. This is
what keeps a claim check or a proposed edit that was computed against older
text from landing on text the author has changed since.

## Markdown

Conversion is done in one place and is bound to the schema above. Parsing uses
a CommonMark parser (markdown-it) with HTML and all extensions off.

A document exported and imported again is the same document, apart from block
ids and annotations, the `origin` of a table and the cases under *Not representable*. This is checked
by a property test over generated documents.

### Mapping

| Document | Exported as | Also read from |
|---|---|---|
| `paragraph` | text, blank line between blocks | lines of a paragraph are joined with a space |
| `heading` level 1–3 | `#`, `##`, `###` | setext headings; levels 4–6 become level 3 |
| `codeBlock` | fenced with backticks, the fence longer than any run of backticks inside; `language` as the info string | `~~~` fences; indented code; only the first word of the info string is kept |
| `blockquote` | `> ` on every line | |
| `bulletList` | `- item`; a list directly after another bullet list uses `*` (then `+`) so they stay two lists | `*`, `+` |
| `orderedList` | `1. item`, numbered from `start`, except that a `start` below 1 is written as 1; a list directly after another uses `1)` | `1)` |
| `listItem` | content indented by the width of the marker; lists whose items are single paragraphs (optionally with a nested list) are written without blank lines | tight and loose lists read the same |
| `horizontalRule` | `---` (`___` directly after a list marker) | `***`, `___` |
| `table` | a GFM pipe table, see *Tables in Markdown* | a GFM pipe table at the top level |
| `hardBreak` | backslash at the end of the line | two trailing spaces |
| `bold` | `**text**` | `__text__` |
| `italic` | `_text_` | `*text*` |
| `code` | `` `text` ``, with a longer fence if the text has backticks | |
| `link` | `[text](href)` | `<https://example.com>`, reference links |
| `claim`, `comment` | not written | never produced by import |
| block `id` | not written | new ids are assigned on import |

Text is escaped so that it reads back as text: characters that would start
Markdown syntax get a backslash (`*`, `` ` ``, `[`, `]`, `<`, `\` always; `#`,
`>`, `-`, `+`, `=`, `~` and `1.` only where they would start a block; `_`
unless it is inside a word; `&` only when it would form a character
reference). Whitespace the parser would trim, and a character next to an
emphasis delimiter that would stop the delimiter from working, are written as
numeric character references (`&#x20;`).

A line break inside a heading is written as a space, since a Markdown heading
is one line.

A link address must start with http://, https:// or mailto: and have no spaces
or control characters. This is the rule under *Links* above, which the server
applies too; on import a link that breaks it stays as its source text.

### Tables in Markdown

A table is written as a header row, a delimiter row and one row for each data row, with a
leading and a trailing pipe and one space between a pipe and a cell:

```markdown
| Suite | Passed | Notes |
| :--- | ---: | --- |
| retrieval-v2 | 6 of 10 | reranker `off` \| see [the log](https://example.com/log) |
| retrieval-v3 | 10 of 10 |  |
```

- The delimiter row is `:---` for `left`, `:---:` for `center`, `---:` for `right` and
  `---` for `null`.
- A cell is written as the inline Markdown of its text, on one line, as a heading's text
  is: marks as in a paragraph, and nothing in it starts a block (a cell that begins `- `
  or `1.` is written as it is). Every `|` in it is written `\|`, in code spans too.
  An empty cell is `|  |`.
- The Markdown is separated from the blocks around it by a blank line, as every block is.
- `origin` and ids are not written, so a table exported and imported again is the same
  table without its link to a source and with new ids. A comment on text in a cell is not
  written in the table; when comments are asked for, it is written after the table, as for any block.
- On import, a pipe table at the top level becomes a `table`: the first row is the header,
  the delimiter row gives `align`, and cells are read as inline Markdown with the same
  rules as a paragraph (a cell cannot hold a hard break, an image or raw HTML, which become
  visible text). A row with fewer cells than the header is filled up with empty cells and a
  row with more is cut to the header's width. A pipe table that the document cannot hold
  (inside a quotation or a list item, more than 12 columns or more than 100 data rows) is
  read as the source text in a paragraph, as before.
- Markdown that a model wrote (a draft, the replacement of an edit it proposed) is read
  **without tables**: a pipe table in it stays visible text in a paragraph, so the claim
  check reads it. Models read tables and never write them (see [tables.md](tables.md#what-the-models-see-and-what-they-cannot-do)).
  A paste, a file imported as the article and the Markdown of a revision of the article
  (which keeps the article's own tables as they are) are read with tables.
- A pipe with a backslash right before it is part of its cell, however many backslashes
  come before that one; this is how the server reads a source's tables too, and the way
  export writes a pipe (`\|`, in code spans too).

For the server, the Markdown of a table is what a model is shown of it
(`groundscribe.document.markdown.table_markdown`, and inside `document_markdown`).

### Export options

`documentToMarkdown(doc, options)`:

- `footnotes: Record<claimId, string>`. Each claim with an entry gets `[^n]`
  after the last of its text, numbered in document order, and the entries are
  listed at the end as `[^n]: text`. The text is plain text and is escaped.
- `comments: Record<commentId, string>`. Each comment with an entry is written
  as a line `<!-- Comment: text -->` after the block in which it starts.
- `includeTodos` (default `true`). When `false`, visible TODO markers are
  left out. The rule: a line of a paragraph is a marker when its text,
  ignoring leading whitespace, starts with `TODO:` (upper case, with the
  colon); lines are the parts of a paragraph between hard breaks. A marker
  line is removed, a paragraph left with no lines is removed, a list item
  whose first paragraph is removed goes with all its content, and a list or
  quotation left empty is removed. Headings, code blocks and a `TODO:` in the
  middle of a line are kept.

### Not representable

Markdown has no form for these, so export leaves them out:

- an empty paragraph, except as the only content of a list item, a quotation
  or the document (an empty first paragraph of a list item is also kept when
  the next block in the item is not a paragraph);
- a hard break at the end of a paragraph;
- marks on a hard break;
- a `language` containing whitespace, a backtick or a pipe (a fence line with a
  pipe would be read back as the header row of a table);
- the `origin` of a table.

### Unsupported input

Nothing in imported Markdown is dropped silently, and nothing becomes HTML.

| Input | Becomes |
|---|---|
| Raw HTML, HTML comments | the source as visible text |
| Footnotes, strikethrough and other extensions | the source as visible text in a paragraph |
| A pipe table inside a quotation or a list item, or with more than 12 columns or 100 data rows | the source as visible text in a paragraph |
| A pipe table in the Markdown of a model (a draft, a proposed edit) | the source as visible text in a paragraph |
| Images | the source `![alt](address)` as visible text |
| A link to anything but `http:`, `https:` or `mailto:` | the source `[text](address)` as visible text |
| Heading levels 4–6 | a level-3 heading |
| A hard break inside a heading | a space |
| A link title | not kept (the link is) |

An exported `<!-- Comment: … -->` line is therefore visible text if the file
is imported again.

Pasting plain text into the editor uses the same parser when the text is
clearly a Markdown document: more than one line, with a heading (`# `), a code
fence, the delimiter row of a table (`| --- | --- |`), or at least two list items.
Otherwise, and inside a code block or a table cell, pasted text stays as it is.

## Keyboard access to annotations

In the editor, `F8` and `Shift+F8` move the caret to the next and previous
annotation. `Alt+Enter` opens the annotation at the caret, as a click would (a
claim before a comment when the text is both). The state icon after a claim
and the number after a comment carry text labels ("Contradicted",
"Comment 2"), so a state is never conveyed by colour alone.
