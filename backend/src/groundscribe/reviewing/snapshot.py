"""Everything a review reads, taken in one short transaction.

The model is called for as long as it takes, and no transaction is open meanwhile, so the
review is written from this picture of the article and of the rounds before it, and says which
saved revision of the article it was taken at. Whatever changed afterwards is the business of
:mod:`groundscribe.reviewing.apply`. Neither the sources nor the claim check are read: the
editor reads the writing, and whether the facts hold is the claim check's business.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from groundscribe.app.runtime import Runtime
from groundscribe.connections.targets import SavedConnection, read_connection
from groundscribe.document import Document
from groundscribe.projects.access import article_of_user
from groundscribe.projects.revisions import RevisionLog
from groundscribe.reviewing.rounds import EarlierRound, earlier_rounds


@dataclass(frozen=True)
class Snapshot:
    user_id: str
    project_id: str
    article_id: str
    #: The saved revision of the article that is read.
    revision_ordinal: int
    document: Document
    #: The rounds before this one that the editor is told of, the oldest first; none when the
    #: writer started over.
    earlier: tuple[EarlierRound, ...]
    #: The saved connection as stored. The client is built from it when the snapshot is done
    #: with, so that no transaction is open while the endpoint's host name is resolved.
    connection: SavedConnection


def take_snapshot(
    session: Session,
    runtime: Runtime,
    *,
    user_id: str,
    article_id: str | None,
    fresh: bool = False,
) -> Snapshot | None:
    """The article as the review reads it, or ``None`` if it is gone or not the user's.

    Raises :class:`~groundscribe.connections.errors.NoModelConnection` if the
    user has no saved connection, and
    :class:`~groundscribe.connections.errors.KeyUnreadable` if its key cannot be read.
    The rounds before are left out when the writer started over (``fresh``). Reads only, and
    builds no client: it is meant to run in a read transaction.
    """
    article = article_of_user(session, article_id, user_id)
    if article is None:
        return None
    revisions = RevisionLog(session, runtime.blobs)
    head = revisions.head(article)
    return Snapshot(
        user_id=user_id,
        project_id=article.project_id,
        article_id=article.id,
        revision_ordinal=head.ordinal,
        document=revisions.document(head),
        earlier=() if fresh else earlier_rounds(session, article),
        connection=read_connection(session, runtime, user_id),
    )


__all__ = ["Snapshot", "take_snapshot"]
