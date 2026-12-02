"""The row locks of whoever writes an article, always taken in one order.

The project's row first, the article's second. A writer of an article also writes something
that names the project (a save moves the project's last change, a job and its operation say
which project they are for), and deleting a project takes the project's row and then those of
its articles. A writer that took the article's row first would then wait for the project's
while the deletion waited for the article's, each holding what the other needs, and
PostgreSQL would end one of them with a deadlock. Whatever else a transaction locks in a
project, the sources and the batches staged for it included, it locks after the project's row.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from groundscribe.db import lock_row
from groundscribe.projects.models import Article, Project


def lock_article(session: Session, article: Article) -> None:
    """Take the row locks of the article's project and of the article, and read both again.

    The article is "not found" when it, or its project, was deleted since it was loaded.
    """
    lock_row(session, session.get_one(Project, article.project_id))
    lock_row(session, article)


__all__ = ["lock_article"]
