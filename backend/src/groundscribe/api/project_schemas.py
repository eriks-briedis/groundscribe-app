"""The shapes the project, document and revision routes accept and return.

A document travels as the editor's own JSON. Its rules are too structural for a
field declaration, so it is typed as an object here and checked by
:func:`groundscribe.document.validate`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, Field, StringConstraints

from groundscribe.document.diff import Change, Granularity, Op
from groundscribe.projects.enums import RevisionKind

#: A bound on free text, far above any valid value. The real rules for a title
#: and a version name live in the projects package, which answers with a
#: sentence and the name of the input.
Text = Annotated[str, Field(max_length=1024)]
Etag = Annotated[str, StringConstraints(max_length=128)]


class Findings(BaseModel):
    """The attached claims of a project that want the writer's attention, by state."""

    contradicted: int
    unsupported: int
    needs_rechecking: int


class ProjectOut(BaseModel):
    """A project in its owner's list."""

    id: str
    title: str
    #: The person named the project; otherwise the title follows the document's
    #: first heading on every save.
    title_is_custom: bool
    created_at: datetime
    updated_at: datetime
    #: The current revision's number and length.
    revision_ordinal: int
    word_count: int
    #: Sources added to the project, whatever their role or state.
    source_count: int
    #: Claims in the current document that are contradicted, not supported or
    #: due for a recheck.
    findings: Findings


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
    title: Text | None = None
    document: dict[str, Any] | None = None


class RenameProjectRequest(BaseModel):
    title: Text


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
    #: The project as the save left it: its title follows the document's
    #: heading unless the person renamed it.
    project: ProjectOut


class SaveConflict(BaseModel):
    """A save or restore refused because the document changed underneath it."""

    detail: str
    current_etag: str
    current_revision: RevisionOut


class NameRevisionRequest(BaseModel):
    #: ``null`` clears the name.
    name: Text | None


class RestoreRevisionRequest(BaseModel):
    base_etag: Etag
    force: bool = False


class RestoredDocument(BaseModel):
    etag: str
    revision: RevisionOut
    document: dict[str, Any]
    project: ProjectOut


class DiffSegment(BaseModel):
    op: Op
    text: str


class DiffBlock(BaseModel):
    """One block of the comparison.

    ``block_type``, ``block_id``, ``level`` and ``depth`` are those of the
    ``against`` revision, or of ``revision`` for a removed block. ``level`` is
    a heading's and otherwise null; ``depth`` counts the quotations, lists and
    list items around the block.
    """

    change: Change
    block_type: str
    block_id: str
    level: int | None
    depth: int
    #: The block's type, heading level or depth differs, whatever its text.
    format_changed: bool
    #: Too long to compare word by word: ``segments`` are the whole of each text.
    coarse: bool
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
    #: The two documents are byte for byte the same.
    identical: bool
    #: They are not, yet no block was added, removed, moved or changed in its
    #: text: only marks, links, rules, list kinds, levels or nesting differ.
    only_formatting: bool
    summary: DiffSummary
    blocks: list[DiffBlock]


__all__ = [
    "CreateProjectRequest",
    "DiffBlock",
    "DiffSegment",
    "DiffSummary",
    "Findings",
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
