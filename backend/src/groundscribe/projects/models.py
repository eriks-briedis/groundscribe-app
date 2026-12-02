"""The project, article and revision tables."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from groundscribe.accounts.models import User
from groundscribe.db import Base, UTCDateTime, enum_column
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.projects.enums import RevisionKind


class Project(Base):
    """A user's project: the sources its articles share, and the articles themselves.

    ``title`` is the project's name. ``title_is_custom`` records that the person named the
    project themselves, which they did by giving it a name when it was made or by renaming it.
    Until then the name is the title of the project's oldest article, and follows it.
    """

    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey(User.id, name="fk_projects_user_id_users"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String, nullable=False)
    title_is_custom: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)


class Article(Base):
    """One article of a project, with the line of revisions of its document.

    ``head_revision_id`` is the current revision and ``document_etag`` the hash
    of its document: what a save must name as its base. Both are set in the
    transaction that creates the article; the revision is nullable only because
    the two tables point at each other.

    ``title_is_custom`` records that the person named the article themselves.
    Until then the title follows the document's.

    ``review_brief`` is the line the writer asked the editor of a review to keep in mind.
    """

    __tablename__ = "articles"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey(Project.id, name="fk_articles_project_id_projects", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String, nullable=False)
    title_is_custom: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    head_revision_id: Mapped[str | None] = mapped_column(
        # Added after both tables exist, since each references the other.
        ForeignKey("revisions.id", name="fk_articles_head_revision_id_revisions", use_alter=True),
        nullable=True,
    )
    document_etag: Mapped[str] = mapped_column(String, nullable=False)
    #: The writer's standing line for the editor of a review, kept for the next one.
    review_brief: Mapped[str | None] = mapped_column(String(500), nullable=True)


class Revision(Base):
    """One saved state of an article's document.

    ``ordinal`` counts from 1 within the article and is how a revision is
    addressed. The document itself is a snapshot in the content store.

    ``created_at`` is when the revision began and ``updated_at`` when its
    document was last written: they differ only for an autosave that absorbed
    later autosaves.

    ``operation_id`` names the model operation that produced the revision, when
    one did. A table name rather than the class, which imports this module.
    """

    __tablename__ = "revisions"
    __table_args__ = (
        UniqueConstraint("article_id", "ordinal", name="uq_revisions_article_ordinal"),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    article_id: Mapped[str] = mapped_column(
        ForeignKey(Article.id, name="fk_revisions_article_id_articles", ondelete="CASCADE"),
        nullable=False,
    )
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_id: Mapped[str] = mapped_column(
        ForeignKey(ArtifactSnapshot.id, name="fk_revisions_snapshot_id_artifact_snapshots"),
        nullable=False,
    )
    kind: Mapped[RevisionKind] = mapped_column(enum_column(RevisionKind), nullable=False)
    name: Mapped[str | None] = mapped_column(String, nullable=True)
    summary: Mapped[str | None] = mapped_column(String, nullable=True)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    restored_from_ordinal: Mapped[int | None] = mapped_column(Integer, nullable=True)
    operation_id: Mapped[str | None] = mapped_column(
        ForeignKey("operations.id", name="fk_revisions_operation_id_operations"), nullable=True
    )


__all__ = ["Article", "Project", "Revision"]
