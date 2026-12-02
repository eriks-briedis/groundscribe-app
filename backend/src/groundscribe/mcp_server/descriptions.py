"""What the server and its tools tell the program that uses them.

Written for a program that has never seen this application: it states what each
call is for, what it needs and the order to use them in, so that nothing has to
be guessed.
"""

from __future__ import annotations

from groundscribe.importing.limits import (
    MAX_CALL_BYTES,
    MAX_CONTENT_CHARS,
    MAX_ITEMS,
    MAX_LIVE_PREVIEWS,
    PREVIEW_LIFETIME,
    UPLOAD_LIFETIME,
)
from groundscribe.sources.formats import READABLE_EXTENSIONS
from groundscribe.sources.limits import MAX_SOURCES_PER_PROJECT, MAX_UPLOAD_BYTES

UPLOAD_PATH = "/mcp/uploads"

PREVIEW_HOURS = int(PREVIEW_LIFETIME.total_seconds() // 3600)
UPLOAD_HOURS = int(UPLOAD_LIFETIME.total_seconds() // 3600)

INSTRUCTIONS = """\
GroundScribe is a writing editor in which every factual claim of an article is checked \
against the writer's own sources. This server adds source material to one of the writer's \
projects, whose articles all draw on them; it never writes, edits or publishes an article.

Order of use: list_projects (or create_project if the writer has no project for this material \
yet), then preview_source_import with the material, then show the writer what the preview says \
will happen (what is new, what changed, what is rejected and why), and only then \
commit_source_import with the import_id. Do not commit a preview the writer has not seen.

Import originals, not summaries: send the text exactly as it is in the file or record, and say \
where it came from in origin (a path relative to its repository, a URL or a record reference). \
The writer will later cite passages of exactly this text. Sending the same origin again imports \
a changed file as a new revision of the same source.

Importing sends nothing to a model. The text is kept in the project and is used by a model only \
when the writer drafts or checks claims with their own model connection. Reading the text of \
what was imported takes a moment after the commit; list_sources shows status ready when it is done.\
"""

LIST_PROJECTS = (
    "List the caller's projects, newest first, with how many articles and sources each holds. "
    "A project's sources are shared by its articles. Use it to find the project the material "
    "belongs to. Read-only."
)

CREATE_PROJECT = (
    "Make a new project, with one empty article, for when the writer has no project for this "
    "material yet. Check list_projects first so that a project is not made twice."
)

LIST_SOURCES = (
    "List the sources of a project with where each came from (origin), its current revision, "
    "its content_hash and whether its text has been read (status). Only sources that are "
    "evidence are shown: an existing draft the writer brought is theirs and is not listed. "
    "Use it to see what is already there and to wait for status ready after a commit. Read-only."
)

GET_SOURCE = (
    "Read one source: its details and its extracted text from offset, at most limit characters "
    "(1 to 50,000 per call; truncated says whether there is more). Use it to check what was "
    "imported. The text is empty until status is ready. An existing draft the writer brought is "
    "not a source here: its id is answered as an unknown one. Read-only."
)

PREVIEW = f"""\
Say what importing a batch of sources into a project would do, without importing anything. \
Send between 1 and {MAX_ITEMS} sources. Each is a title and either its text as content (up to \
{MAX_CONTENT_CHARS:,} characters, verbatim) or the upload_id of a file you uploaded first; add \
origin (strongly recommended), origin_revision, origin_author and origin_recorded_at where you \
know them. The server computes the content hashes itself.

Each item comes back as add (a new source), update (the same origin, or without an origin the \
same title, exists with different content, so committing adds a new revision of it and claims \
checked against the old text become out of date), unchanged (the same content is there, so no \
revision is added; a source that has no origin and holds exactly these bytes counts as the same \
one, and committing records the origin on it; a newer origin_revision, origin_author or \
origin_recorded_at is recorded on the current revision) or rejected (with the reason and what to \
change; the other items are still previewed). The preview can be committed with \
commit_source_import for {PREVIEW_HOURS} hour; at most {MAX_LIVE_PREVIEWS} previews wait at once, \
and a new one removes the oldest. An existing draft the writer brought is never matched or \
replaced. Show the writer the preview before you commit it.

To send a file from disk instead of pasting it (a large file, or a PDF or Word file), upload it \
first with an HTTP POST to this endpoint's own address followed by /uploads, which is the path \
{UPLOAD_PATH} on the same server, as multipart/form-data with the file in the form field "file" \
and the same header you use here, "Authorization: Bearer <access key>". For example: \
curl -H "Authorization: Bearer $KEY" -F file=@results.csv https://HOST{UPLOAD_PATH}. \
The answer holds upload_id, which you pass in an item. Files can be up to \
{MAX_UPLOAD_BYTES // 1024 // 1024} MB and are kept {UPLOAD_HOURS} hours. \
Readable files: {", ".join(READABLE_EXTENSIONS)}. A call can carry up to \
{MAX_CALL_BYTES // 1024 // 1024} MB; a project holds up to {MAX_SOURCES_PER_PROJECT} sources. \
Read-only for the project: nothing is added to it.\
"""

COMMIT = (
    "Import the batch that preview_source_import described, exactly as previewed: the stored "
    "items are imported, not anything sent again. Each item is judged again against the project "
    "as it is now. Committing the same import_id again returns the same result and adds nothing, "
    "so it is safe to repeat. Reading the text of what was added or changed is queued; call "
    "list_sources to see when it is ready. Imported sources are evidence, not drafts. For an "
    "unchanged item, a place or a newer revision, author or time that the preview carried is "
    "recorded without adding a revision."
)

__all__ = [
    "COMMIT",
    "CREATE_PROJECT",
    "GET_SOURCE",
    "INSTRUCTIONS",
    "LIST_PROJECTS",
    "LIST_SOURCES",
    "PREVIEW",
    "UPLOAD_PATH",
]
