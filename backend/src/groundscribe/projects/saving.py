"""Saving a document, and restoring an earlier one.

**Nothing is overwritten silently.** A save names the etag of the document it
started from. If the project has moved on since (another tab saved), the save
is refused with the current state, and the client decides: reload, or send its
own again with ``force``.

**A writing session does not leave a revision per pause.** An autosave that
continues from the head, while the head is itself a recent autosave, replaces
that revision's document. A session therefore leaves a revision at least every
:data:`AUTOSAVE_WINDOW`, and anything the person saved, named or restored stays
exactly as it was. So does text a forced save writes over.

Neither needs a model, a score or an approval.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.document import parse
from groundscribe.observability.logging import Correlation, event_logger
from groundscribe.projects.content import Prepared, measured
from groundscribe.projects.enums import RevisionKind
from groundscribe.projects.models import Project, Revision
from groundscribe.projects.revisions import RevisionLog

#: How long an autosave revision keeps absorbing the autosaves that follow it,
#: counted from when it was created.
AUTOSAVE_WINDOW = timedelta(minutes=10)

_log = event_logger(__name__)


@dataclass(frozen=True)
class Saved:
    """The project's state after a save: its etag and head revision."""

    etag: str
    revision: Revision


@dataclass(frozen=True)
class Conflict:
    """The save was based on a document that is no longer current. Nothing changed."""

    current_etag: str
    current_revision: Revision


class DocumentSaver:
    """Writes to a project's document. Bound to a session; never commits."""

    def __init__(self, session: Session, log: RevisionLog, *, clock: Clock) -> None:
        self._session = session
        self._log = log
        self._clock = clock

    def save(
        self,
        project: Project,
        prepared: Prepared,
        *,
        base_etag: str,
        checkpoint: bool = False,
        force: bool = False,
    ) -> Saved | Conflict:
        """Make ``prepared`` the project's document.

        ``checkpoint`` is the person pressing save: it always leaves a ``saved``
        revision. Without it this is an autosave, which may be absorbed.
        """
        head = self._locked_head(project)
        if prepared.etag == project.document_etag:
            # Already stored. Pressing save on an autosave still marks the spot.
            if checkpoint and _is_plain_autosave(head):
                head.kind = RevisionKind.SAVED
            return Saved(project.document_etag, head)
        continues_head = base_etag == project.document_etag
        if not continues_head and not force:
            return Conflict(project.document_etag, head)

        now = self._clock()
        # A forced save replaces somebody else's text, which must stay in history.
        if not checkpoint and continues_head and _absorbs(head, now):
            self._log.replace_head_document(project, prepared, now=now)
            return Saved(prepared.etag, head)
        kind = RevisionKind.SAVED if checkpoint else RevisionKind.AUTOSAVE
        return Saved(prepared.etag, self._log.append(project, prepared, kind=kind, now=now))

    def restore(
        self, project: Project, ordinal: int, *, base_etag: str, force: bool = False
    ) -> Saved | Conflict:
        """Make revision ``ordinal``'s document current again, as a new revision.

        History is only added to: the restored revision and everything after it
        stay where they are.
        """
        head = self._locked_head(project)
        source = self._log.get(project, ordinal)
        if base_etag != project.document_etag and not force:
            return Conflict(project.document_etag, head)
        content = self._log.content(source)
        restored = self._log.append(
            project,
            measured(parse(content), content),
            kind=RevisionKind.RESTORED,
            now=self._clock(),
            summary=f"Restored revision {ordinal}",
            restored_from_ordinal=ordinal,
        )
        _log.info(
            "document.restored",
            Correlation(user_id=project.user_id, project_id=project.id),
            ordinal=restored.ordinal,
            restored_from=ordinal,
        )
        return Saved(project.document_etag, restored)

    def _locked_head(self, project: Project) -> Revision:
        """The head revision, read after taking the project's row lock.

        Two saves to one project then run one after the other, and the second
        sees what the first wrote. SQLite needs no row lock: a writing
        transaction there already holds the database's.
        """
        self._session.refresh(project, with_for_update=True)
        return self._log.head(project)


def _is_plain_autosave(revision: Revision) -> bool:
    return revision.kind is RevisionKind.AUTOSAVE and revision.name is None


def _absorbs(head: Revision, now: datetime) -> bool:
    """Whether an autosave arriving ``now`` replaces ``head``'s document."""
    return _is_plain_autosave(head) and now - head.created_at < AUTOSAVE_WINDOW


__all__ = ["AUTOSAVE_WINDOW", "Conflict", "DocumentSaver", "Saved"]
