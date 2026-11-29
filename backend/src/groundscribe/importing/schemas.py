"""The shapes of an import: what is sent for a preview and what a preview and a commit answer.

They are the protocol's own types, so the descriptions below are what a program
reads in a tool's schema. The limits are stated here and checked by
:mod:`groundscribe.importing.previews`, which rejects an item that breaks one
instead of refusing the whole call.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from groundscribe.importing.limits import MAX_CONTENT_CHARS
from groundscribe.sources.formats import TEXT_EXTENSIONS
from groundscribe.sources.limits import (
    MAX_NAME_LENGTH,
    MAX_ORIGIN_DETAIL_LENGTH,
    MAX_ORIGIN_LENGTH,
)

#: Said with every preview and every commit: what importing does with the text.
NOTICE = (
    "Imported text is kept in the project. It is sent to the writer's own model connection "
    "only when they draft an article or check claims; importing sends nothing to a model."
)


class SourceInput(BaseModel):
    """One source to import: its text or an uploaded file, and where it came from."""

    title: str = Field(
        description=(
            f"What the writer sees in the source list, 1 to {MAX_NAME_LENGTH} characters. "
            "Say what the source is, for example 'Evaluation results, March run'."
        )
    )
    content: str | None = Field(
        default=None,
        description=(
            f"The original text, verbatim, up to {MAX_CONTENT_CHARS:,} characters. Do not "
            "summarise, shorten or reformat it: what the writer cites later is exactly this text. "
            "Give either content or upload_id."
        ),
    )
    upload_id: str | None = Field(
        default=None,
        description=(
            "The upload_id of a file sent to the upload endpoint described in this tool's "
            "description. Use it for a file that is large, or that is a PDF or a Word file. "
            "Give either content or upload_id."
        ),
    )
    file_name: str | None = Field(
        default=None,
        description=(
            "With content only: a name whose extension says how the text is read, such as "
            f"results.csv, notes.md or run.json. Text extensions: {', '.join(TEXT_EXTENSIONS)}. "
            "The default is '<title>.md'. With upload_id the uploaded file's own name is used."
        ),
    )
    origin: str | None = Field(
        default=None,
        description=(
            f"Where the original lives, up to {MAX_ORIGIN_LENGTH:,} characters: a file path "
            "relative to its repository, a URL, or a record reference. Strongly recommended: "
            "it is shown to the writer, and the same origin on a later import is recognised as "
            "the same source, so a changed file becomes a new revision instead of a duplicate. "
            "It is compared as the exact string, so use the same form every time for the same "
            "original, for example always the path relative to the repository root with forward "
            "slashes. It is never opened or fetched."
        ),
    )
    origin_revision: str | None = Field(
        default=None,
        description=(
            f"Which version of the original this is, up to {MAX_ORIGIN_DETAIL_LENGTH} characters: "
            "a commit, a record revision or a version label."
        ),
    )
    origin_author: str | None = Field(
        default=None,
        description=(
            f"Who wrote or said it, up to {MAX_ORIGIN_DETAIL_LENGTH} characters, as the "
            "original states it."
        ),
    )
    origin_recorded_at: str | None = Field(
        default=None,
        description=(
            "When the original was written or recorded, as an ISO 8601 date or time such as "
            "2026-03-04 or 2026-03-04T12:00:00Z. A time without a zone is read as UTC."
        ),
    )


class ProjectRef(BaseModel):
    id: str
    title: str


class PreviewAction(StrEnum):
    ADD = "add"
    UPDATE = "update"
    UNCHANGED = "unchanged"
    REJECTED = "rejected"


class PreviewItem(BaseModel):
    """What committing would do with one item."""

    index: int = Field(description="The item's position in the list that was sent, counted from 0.")
    title: str
    action: PreviewAction = Field(
        description=(
            "add: a new source. update: a source with the same origin (or, without an origin, "
            "the same title) exists with different content, so a new revision of it is added. "
            "unchanged: it exists with the same content, so no revision is added; a source that "
            "has no origin and holds exactly these bytes counts as this one, and its origin is "
            "recorded when you commit. rejected: see reason."
        )
    )
    reason: str | None = Field(description="For a rejected item: why, and what to change.")
    source_id: str | None = Field(
        description="For update and unchanged: the existing source it matches."
    )
    size_bytes: int | None = Field(description="The size of the original. Null if it was not read.")
    content_hash: str | None = Field(
        description=(
            "SHA-256 of the original, in lower-case hex, as the server computed it. Null if the "
            "item was rejected before it was read."
        )
    )
    format: str | None = Field(
        description=(
            "How the text is read: markdown, plain, csv, tsv, pdf or docx. "
            "Null if the item was rejected before it was known."
        )
    )


class PreviewCounts(BaseModel):
    add: int
    update: int
    unchanged: int
    rejected: int


class ImportPreview(BaseModel):
    """What a batch would do. Nothing has been added to the project."""

    import_id: str = Field(description="Pass this to commit_source_import to import this batch.")
    project: ProjectRef
    expires_at: datetime = Field(description="The preview can be committed until this time.")
    items: list[PreviewItem]
    counts: PreviewCounts
    notice: str


class CommitResult(StrEnum):
    ADDED = "added"
    UPDATED = "updated"
    UNCHANGED = "unchanged"
    SKIPPED = "skipped"
    FAILED = "failed"


class CommitItem(BaseModel):
    """What committing did with one item."""

    index: int
    title: str
    result: CommitResult = Field(
        description=(
            "added, updated (a new revision), unchanged (nothing was done), skipped (it was "
            "rejected in the preview) or failed (see reason)."
        )
    )
    source_id: str | None
    revision: int | None = Field(description="The source's current revision, counted from 1.")
    reason: str | None


class CommitCounts(BaseModel):
    added: int
    updated: int
    unchanged: int
    skipped: int
    failed: int


class ImportResult(BaseModel):
    """What committing a batch did."""

    project: ProjectRef
    items: list[CommitItem]
    counts: CommitCounts
    notice: str = Field(description="Says that reading the text has been queued, when it has.")
    url_path: str = Field(
        description="Where the writer finds the project's sources in the web app."
    )


class UploadedFile(BaseModel):
    """What the upload endpoint answers: the id to name the file by in a preview."""

    upload_id: str
    file_name: str
    size_bytes: int
    content_hash: str
    expires_at: datetime


__all__ = [
    "NOTICE",
    "CommitCounts",
    "CommitItem",
    "CommitResult",
    "ImportPreview",
    "ImportResult",
    "PreviewAction",
    "PreviewCounts",
    "PreviewItem",
    "ProjectRef",
    "SourceInput",
    "UploadedFile",
]
