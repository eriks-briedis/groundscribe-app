"""The shapes the source routes accept and return."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from groundscribe.sources.enums import LocatorKind, RevisionStatus, SegmentKind, SourceRole

#: A bound on free text, far above any valid value. The real rules for a name
#: and for pasted text live in the sources package, which answers with a
#: sentence and the name of the input.
Text = Annotated[str, Field(max_length=1024)]


class LineLocator(BaseModel):
    """A passage of a text file: its first and last line, counted from 1."""

    model_config = ConfigDict(extra="forbid")

    line_start: int
    line_end: int


class PageLocator(BaseModel):
    """A passage of a PDF: its page, and which paragraph of the page, counted from 1."""

    model_config = ConfigDict(extra="forbid")

    page: int
    paragraph: int | None = None


class ParagraphLocator(BaseModel):
    """A passage of a Word file: which block of it, counted from 1."""

    model_config = ConfigDict(extra="forbid")

    paragraph: int


class RowLocator(BaseModel):
    """A row of a table: its number (the header is row 0) and the header's names."""

    model_config = ConfigDict(extra="forbid")

    row: int
    columns: list[str]


Locator = LineLocator | PageLocator | ParagraphLocator | RowLocator


class SourceRevisionOut(BaseModel):
    """One version of a source's file, and how reading it went."""

    model_config = ConfigDict(from_attributes=True)

    ordinal: int
    status: RevisionStatus
    #: One sentence for the person: why the file is unreadable, or what was left unread.
    status_detail: str | None
    locator_kind: LocatorKind
    segment_count: int
    char_count: int
    size_bytes: int
    #: SHA-256 of the original, in lower-case hex.
    content_hash: str
    created_at: datetime
    extracted_at: datetime | None
    #: The job reading it, while ``status`` is ``processing``; follow it at
    #: ``GET /jobs/{job_id}/events``.
    job_id: str | None
    #: Which version of the original this is (a commit, a version label), as whoever
    #: brought it said. Null for a file added in the web app.
    origin_revision: str | None
    #: Who wrote or said it, as whoever brought it said.
    origin_author: str | None
    #: When the original was written or recorded.
    origin_recorded_at: datetime | None


class SourceOut(BaseModel):
    """A source with its current revision."""

    id: str
    name: str
    #: Where the original lives, as whoever brought it said: a path in a repository, an
    #: address or a record reference. Null for a file added in the web app.
    origin: str | None
    media_type: str
    role: SourceRole
    created_at: datetime
    updated_at: datetime
    revision: SourceRevisionOut


class SourceDetail(SourceOut):
    #: Every revision, newest first.
    revisions: list[SourceRevisionOut]


class SourceRef(BaseModel):
    id: str
    name: str


class SegmentOut(BaseModel):
    """A passage of a revision's text and where it is."""

    model_config = ConfigDict(from_attributes=True)

    ordinal: int
    kind: SegmentKind
    text: str
    locator: Locator
    #: Offsets into the revision's whole text (``GET .../text``); the end is excluded.
    char_start: int
    char_end: int


class SegmentPage(BaseModel):
    total: int
    segments: list[SegmentOut]


class SourceText(BaseModel):
    text: str
    locator_kind: LocatorKind
    char_count: int


class SourceChanges(BaseModel):
    """How a revision's segments differ from the revision before it."""

    previous_ordinal: int | None
    #: Segments of this revision that the previous one has no match for.
    added: list[int]
    #: Segments of the previous revision that this one has no match for.
    removed_count: int


class SearchHit(BaseModel):
    source: SourceRef
    revision_ordinal: int
    segment: SegmentOut
    score: float


class PasteSourceRequest(BaseModel):
    name: Text
    text: str
    role: SourceRole = SourceRole.SOURCE


class UpdateSourceRequest(BaseModel):
    name: Text | None = None
    role: SourceRole | None = None


__all__ = [
    "LineLocator",
    "Locator",
    "PageLocator",
    "ParagraphLocator",
    "PasteSourceRequest",
    "RowLocator",
    "SearchHit",
    "SegmentOut",
    "SegmentPage",
    "SourceChanges",
    "SourceDetail",
    "SourceOut",
    "SourceRef",
    "SourceRevisionOut",
    "SourceText",
    "UpdateSourceRequest",
]
