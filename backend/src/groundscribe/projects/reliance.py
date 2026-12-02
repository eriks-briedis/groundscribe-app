"""Which articles of a project rest on which of its sources.

An article rests on a source when a claim marked in it has a link to a passage of the source,
or when one of its tables was copied from the source. Every article of a project may use any
of its sources and none is expected to use them all, so this is information for the writer
about a change to a source, never a rule: it holds nothing back.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.claims.models import Claim, ClaimEvidence
from groundscribe.document import table_nodes
from groundscribe.projects.access import articles_of
from groundscribe.projects.models import Article, Project
from groundscribe.projects.revisions import RevisionLog
from groundscribe.storage.blob_store import BlobStorage


class Reliance:
    """The articles of a project that rest on its sources. Bound to a session; reads only."""

    def __init__(self, session: Session, blobs: BlobStorage) -> None:
        self._session = session
        self._log = RevisionLog(session, blobs)

    def on_sources(self, project: Project) -> dict[str, list[Article]]:
        """For each source that an article rests on, those articles, the one saved last first.

        A source nothing rests on is absent.
        """
        articles = {
            article.id: (article, head) for article, head in articles_of(self._session, project)
        }
        resting: dict[str, dict[str, Article]] = {}
        for source_id, article_id in self._cited(project):
            resting.setdefault(source_id, {})[article_id] = articles[article_id][0]
        for article, head in articles.values():
            for table in table_nodes(self._log.document(head)):
                origin = table["attrs"].get("origin")
                if origin:
                    resting.setdefault(origin["sourceId"], {})[article.id] = article
        return {
            source_id: [article for article, _ in articles.values() if article.id in found]
            for source_id, found in resting.items()
        }

    def _cited(self, project: Project) -> list[tuple[str, str]]:
        """The sources linked from claims marked in the project's articles, with the article."""
        rows = self._session.execute(
            select(ClaimEvidence.source_id, Claim.article_id)
            .join(Claim, Claim.id == ClaimEvidence.claim_id)
            .join(Article, Article.id == Claim.article_id)
            .where(Article.project_id == project.id, Claim.attached.is_(True))
            .distinct()
        )
        return [(source_id, article_id) for source_id, article_id in rows]


__all__ = ["Reliance"]
