"""The shapes the project, article, document and revision routes accept and return.

A document travels as the editor's own JSON. Its rules are too structural for a
field declaration, so it is typed as an object here and checked by
:func:`groundscribe.document.validate`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, Field, StringConstraints

from groundscribe.api.claim_schemas import ClaimCounts
from groundscribe.document.diff import Change, Granularity, Op
from groundscribe.projects.enums import RevisionKind

#: A bound on free text, far above any valid value. The real rules for a title
#: and a version name live in the projects package, which answers with a
#: sentence and the name of the input.
Text = Annotated[str, Field(max_length=1024)]
Etag = Annotated[str, StringConstraints(max_length=128)]


class Findings(BaseModel):
    """The attached claims of an article that want the writer's attention, by state."""

    contradicted: int
    unsupported: int
    needs_rechecking: int


class ProjectOut(BaseModel):
    """A project in its owner's list: the sources its articles share, and the articles."""

    id: str
    #: The project's name: the person's own once they gave it or renamed the project, else the
    #: title of its oldest article, which it follows. It keeps the name it has when the project
    #: has no article.
    title: str
    created_at: datetime
    #: When the current document of one of its articles last changed (a save, a restore, a new
    #: or copied article). Renaming, changing a source and deleting an article do not move it.
    updated_at: datetime
    #: Articles in the project. It may have none.
    article_count: int
    #: Sources added to the project, whatever their role or state.
    source_count: int


class ArticleOut(BaseModel):
    """An article of a project."""

    id: str
    project_id: str
    #: The person named the article; otherwise the title follows the document's first
    #: heading on every save.
    title: str
    title_is_custom: bool
    created_at: datetime
    #: When its document was last saved.
    updated_at: datetime
    #: The current revision's number and length.
    revision_ordinal: int
    word_count: int
    #: Claims in the current document that are contradicted, not supported or
    #: due for a recheck.
    findings: Findings


class ArticleSummary(ArticleOut):
    """An article in its project's list, with what the list shows of its comments and claims."""

    #: Comments whose mark is in the article and that no accepted edit has answered yet,
    #: and notes on the whole article that no accepted revision has.
    open_comment_count: int
    #: How many of the claims marked in the current document are in each state.
    claim_summary: ClaimCounts


class ArticleList(BaseModel):
    """The articles of a project, the one whose document was saved last first."""

    articles: list[ArticleSummary]


class CreatedProject(ProjectOut):
    """A project just made, with the article it starts with."""

    article: ArticleOut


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
    #: The project's name; without one it is named for the document's title.
    title: Text | None = None
    #: The first article's document; without one, an empty page.
    document: dict[str, Any] | None = None


class RenameProjectRequest(BaseModel):
    title: Text


class CreateArticleRequest(BaseModel):
    #: The article's own title; without one it follows the document's first heading.
    title: Text | None = None
    #: The article's document; without one, an empty page.
    document: dict[str, Any] | None = None


class RenameArticleRequest(BaseModel):
    title: Text


class OpenedDocument(BaseModel):
    """What the editor needs to open an article."""

    article: ArticleOut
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
    #: The article as the save left it: its title follows the document's
    #: heading unless the person renamed it.
    article: ArticleOut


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
    article: ArticleOut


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
    "ArticleList",
    "ArticleOut",
    "ArticleSummary",
    "CreateArticleRequest",
    "CreateProjectRequest",
    "CreatedProject",
    "DiffBlock",
    "DiffSegment",
    "DiffSummary",
    "Findings",
    "NameRevisionRequest",
    "OpenedDocument",
    "ProjectOut",
    "RenameArticleRequest",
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
