"""The title of a project or an article, as it is stored, and what the project's follows."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.accounts.errors import InvalidInput
from groundscribe.projects.models import Article, Project

MAX_TITLE_LENGTH = 200


def clean_title(title: str) -> str:
    """A title as it is stored: trimmed, and of a usable length."""
    cleaned = title.strip()
    if not cleaned or len(cleaned) > MAX_TITLE_LENGTH:
        raise InvalidInput(
            f"The title must be 1 to {MAX_TITLE_LENGTH} characters long.", field="title"
        )
    return cleaned


def follow_oldest_article(session: Session, project: Project) -> None:
    """Name the project for its oldest article, unless the person named it themselves.

    A project that has no article keeps the name it has.
    """
    if project.title_is_custom:
        return
    oldest = session.scalars(
        select(Article)
        .where(Article.project_id == project.id)
        .order_by(Article.created_at, Article.id)
        .limit(1)
    ).one_or_none()
    if oldest is not None:
        project.title = oldest.title


__all__ = ["MAX_TITLE_LENGTH", "clean_title", "follow_oldest_article"]
