"""Finding articles: in a project, for a request, or for the user a job works for.

An article that is not in the project asked about is "No such article.", whoever owns it.
A job reads and writes an article long after the request that asked for it, with only the
ids the request left on the job; one that is gone, or is not in one of the user's projects,
is the same answer: there is nothing to work on.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.accounts.errors import NotFound
from groundscribe.projects.models import Article, Project, Revision


def article_in_project(session: Session, project: Project, article_id: str) -> Article:
    """The project's article; one that is in another project, or none, is not found."""
    article = session.get(Article, article_id)
    if article is None or article.project_id != project.id:
        raise NotFound("No such article.")
    return article


def articles_of(session: Session, project: Project) -> list[tuple[Article, Revision]]:
    """The project's articles with their head revisions, the one changed last first."""
    rows = session.execute(
        select(Article, Revision)
        .join(Revision, Revision.id == Article.head_revision_id)
        .where(Article.project_id == project.id)
        .order_by(Article.updated_at.desc(), Article.id)
    )
    return [(article, head) for article, head in rows]


def article_of_user(session: Session, article_id: str | None, user_id: str) -> Article | None:
    """The article, if it is in a project of ``user_id``; ``None`` when it is not."""
    if article_id is None:
        return None
    return session.scalars(
        select(Article)
        .join(Project, Project.id == Article.project_id)
        .where(Article.id == article_id, Project.user_id == user_id)
    ).one_or_none()


__all__ = ["article_in_project", "article_of_user", "articles_of"]
