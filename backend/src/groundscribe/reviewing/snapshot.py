"""Everything a review reads, taken in one short transaction.

The model is called for as long as it takes, and no transaction is open meanwhile, so the
review is written from this picture of the article and its claims, and says which saved
revision of the article it was taken at. Whatever changed afterwards is the business of
:mod:`groundscribe.reviewing.apply`. The sources are not read: the editor is told what the
claim check found, not what the sources say.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from groundscribe.app.runtime import Runtime
from groundscribe.claims.enums import ClaimState
from groundscribe.claims.ledger import ClaimLedger
from groundscribe.connections.targets import SavedConnection, read_connection
from groundscribe.document import Document
from groundscribe.projects.models import Project
from groundscribe.projects.revisions import RevisionLog


@dataclass(frozen=True)
class ClaimView:
    """A claim of the article as the review read it."""

    text: str
    state: ClaimState


@dataclass(frozen=True)
class Snapshot:
    user_id: str
    project_id: str
    #: The saved revision of the article that is read.
    revision_ordinal: int
    document: Document
    #: The claims marked in the article, oldest first.
    claims: tuple[ClaimView, ...]
    #: The saved connection as stored. The client is built from it when the snapshot is done
    #: with, so that no transaction is open while the endpoint's host name is resolved.
    connection: SavedConnection


def take_snapshot(
    session: Session, runtime: Runtime, *, user_id: str, project_id: str | None
) -> Snapshot | None:
    """The project as the review reads it, or ``None`` if it is gone or not the user's.

    Raises :class:`~groundscribe.connections.errors.NoModelConnection` if the
    user has no saved connection, and
    :class:`~groundscribe.connections.errors.KeyUnreadable` if its key cannot be read.
    Reads only, and builds no client: it is meant to run in a read transaction.
    """
    project = None if project_id is None else session.get(Project, project_id)
    if project is None or project.user_id != user_id:
        return None
    revisions = RevisionLog(session, runtime.blobs)
    head = revisions.head(project)
    return Snapshot(
        user_id=user_id,
        project_id=project.id,
        revision_ordinal=head.ordinal,
        document=revisions.document(head),
        claims=tuple(
            ClaimView(claim.text, claim.state)
            for claim in ClaimLedger(session).listing(project)
            if claim.attached
        ),
        connection=read_connection(session, runtime, user_id),
    )


__all__ = ["ClaimView", "Snapshot", "take_snapshot"]
