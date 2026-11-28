"""The shapes the project, document and revision routes accept and return.

A document travels as the editor's own JSON. Its rules are too structural for a
field declaration, so it is typed as an object here and checked by
:func:`groundscribe.document.validate`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, StringConstraints

from groundscribe.document.diff import Change, Granularity, Op
from groundscribe.projects.enums import RevisionKind

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
RevisionName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Etag = Annotated[str, StringConstraints(max_length=128)]


class ProjectOut(BaseModel):
    """A project in its owner's list."""

    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    last_opened_at: datetime
    #: The current revision's number and length.
    revision_ordinal: int
    word_count: int


class RevisionOut(BaseModel):
    """One revision, without its document."""

    ordinal: int
    kind: RevisionKind
    name: str | None
    summary: str | None
    word_count: int
    created_at: datetime
    updated_at: datetime
    is_head: bool


class RevisionDetail(RevisionOut):
    document: dict[str, Any]


class CreateProjectRequest(BaseModel):
    title: Title | None = None
    document: dict[str, Any] | None = None


class RenameProjectRequest(BaseModel):
    title: Title


class OpenedDocument(BaseModel):
    """What the editor needs to open a project."""

    project: ProjectOut
    document: dict[str, Any]
    etag: str
    revision: RevisionOut


class SaveDocumentRequest(BaseModel):
    document: dict[str, Any]
    #: The etag of the document this one was edited from.
    base_etag: Etag
    #: The person pressed save: always leaves a revision of its own.
    checkpoint: bool = False
    #: Save over a document that changed since ``base_etag``.
    force: bool = False


class SavedDocument(BaseModel):
    etag: str
    revision: RevisionOut
    saved_at: datetime


class SaveConflict(BaseModel):
    """A save or restore refused because the document changed underneath it."""

    detail: str
    current_etag: str
    current_revision: RevisionOut


class NameRevisionRequest(BaseModel):
    #: ``null`` clears the name.
    name: RevisionName | None


class RestoreRevisionRequest(BaseModel):
    base_etag: Etag
    force: bool = False


class RestoredDocument(BaseModel):
    etag: str
    revision: RevisionOut
    document: dict[str, Any]


class DiffSegment(BaseModel):
    op: Op
    text: str


class DiffBlock(BaseModel):
    change: Change
    block_type: str
    block_id: str
    segments: list[DiffSegment]


class DiffSummary(BaseModel):
    words_added: int
    words_removed: int


class RevisionDiff(BaseModel):
    """How ``against`` differs from ``revision``.

    A ``delete`` segment is text only in ``revision``; an ``insert`` segment is
    text only in ``against``.
    """

    revision: RevisionOut
    against: RevisionOut
    granularity: Granularity
    summary: DiffSummary
    blocks: list[DiffBlock]


__all__ = [
    "CreateProjectRequest",
    "DiffBlock",
    "DiffSegment",
    "DiffSummary",
    "NameRevisionRequest",
    "OpenedDocument",
    "ProjectOut",
    "RenameProjectRequest",
    "RestoreRevisionRequest",
    "RestoredDocument",
    "RevisionDetail",
    "RevisionDiff",
    "RevisionOut",
    "SaveConflict",
    "SaveDocumentRequest",
    "SavedDocument",
]
