"""Saving a document, and restoring an earlier one.

**Nothing is overwritten silently.** A save names the etag of the document it
started from. If the article has moved on since (another tab saved), the save
is refused with the current state, and the client decides: reload, or send its
own again with ``force``.

**A writing session does not leave a revision per pause.** An autosave that
continues from the head, while the head is itself a recent autosave, replaces
that revision's document. A session therefore leaves a revision at least every
:data:`AUTOSAVE_WINDOW`, and anything the person saved, named or restored stays
exactly as it was. A forced save always adds a revision, so the text it writes
over stays too.

Neither needs a model, a score or an approval.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.document import Document, parse
from groundscribe.observability.logging import Correlation, event_logger
from groundscribe.projects.content import Prepared, measured
from groundscribe.projects.enums import RevisionKind
from groundscribe.projects.models import Article, Revision
from groundscribe.projects.revisions import RevisionLog

#: How long an autosave revision keeps absorbing the autosaves that follow it,
#: counted from when it was created.
AUTOSAVE_WINDOW = timedelta(minutes=10)

#: Told of every new head document, in the transaction that stored it: the
#: article, the document, the head revision's ordinal and the time. What a save
#: owes the rest of the application, without this module knowing what that is.
Reconcile = Callable[[Article, Document, int, datetime], None]

_log = event_logger(__name__)


@dataclass(frozen=True)
class Saved:
    """The article's state after a save: its etag and head revision."""

    etag: str
    revision: Revision


@dataclass(frozen=True)
class Conflict:
    """The save was based on a document that is no longer current. Nothing changed."""

    current_etag: str
    current_revision: Revision


class DocumentSaver:
    """Writes to an article's document. Bound to a session; never commits."""

    def __init__(
        self,
        session: Session,
        log: RevisionLog,
        *,
        clock: Clock,
        reconcile: Reconcile | None = None,
    ) -> None:
        self._session = session
        self._log = log
        self._clock = clock
        self._reconcile = reconcile

    def save(
        self,
        article: Article,
        prepared: Prepared,
        *,
        base_etag: str,
        checkpoint: bool = False,
        force: bool = False,
    ) -> Saved | Conflict:
        """Make ``prepared`` the article's document.

        ``checkpoint`` is the person pressing save: it always leaves a ``saved``
        revision. Without it this is an autosave, which may be absorbed.
        """
        head = self._locked_head(article)
        if prepared.etag == article.document_etag:
            # Already stored. Pressing save on an autosave still marks the spot.
            if checkpoint and _is_plain_autosave(head):
                head.kind = RevisionKind.SAVED
            return Saved(article.document_etag, head)
        continues_head = base_etag == article.document_etag
        if not continues_head and not force:
            return Conflict(article.document_etag, head)

        now = self._clock()
        # A forced save always adds a revision: even when it names the current
        # etag, as "keep mine" does after a 409, the head may be another tab's.
        if not checkpoint and not force and continues_head and _absorbs(head, now):
            self._log.replace_head_document(article, prepared, now=now)
            return self._reconciled(article, prepared, head, now)
        kind = RevisionKind.SAVED if checkpoint else RevisionKind.AUTOSAVE
        revision = self._log.append(article, prepared, kind=kind, now=now)
        return self._reconciled(article, prepared, revision, now)

    def restore(
        self, article: Article, ordinal: int, *, base_etag: str, force: bool = False
    ) -> Saved | Conflict:
        """Make revision ``ordinal``'s document current again, as a new revision.

        History is only added to: the restored revision and everything after it
        stay where they are.
        """
        head = self._locked_head(article)
        source = self._log.get(article, ordinal)
        if base_etag != article.document_etag and not force:
            return Conflict(article.document_etag, head)
        content = self._log.content(source)
        prepared = measured(parse(content), content)
        now = self._clock()
        restored = self._log.append(
            article,
            prepared,
            kind=RevisionKind.RESTORED,
            now=now,
            summary=f"Restored revision {ordinal}",
            restored_from_ordinal=ordinal,
        )
        _log.info(
            "document.restored",
            Correlation(project_id=article.project_id, article_id=article.id),
            ordinal=restored.ordinal,
            restored_from=ordinal,
        )
        return self._reconciled(article, prepared, restored, now)

    def _reconciled(
        self, article: Article, prepared: Prepared, revision: Revision, now: datetime
    ) -> Saved:
        if self._reconcile is not None:
            self._reconcile(article, prepared.document, revision.ordinal, now)
        return Saved(prepared.etag, revision)

    def _locked_head(self, article: Article) -> Revision:
        """The head revision, read after taking the article's row lock."""
        self._log.lock(article)
        return self._log.head(article)


def _is_plain_autosave(revision: Revision) -> bool:
    return revision.kind is RevisionKind.AUTOSAVE and revision.name is None


def _absorbs(head: Revision, now: datetime) -> bool:
    """Whether an autosave arriving ``now`` replaces ``head``'s document."""
    return _is_plain_autosave(head) and now - head.created_at < AUTOSAVE_WINDOW


__all__ = ["AUTOSAVE_WINDOW", "Conflict", "DocumentSaver", "Saved"]
