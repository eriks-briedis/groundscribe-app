"""What the rest of the application is told when a source changes.

Defined here, and implemented elsewhere, so that sources do not import what
depends on them. Each call runs in the transaction that made the change.
"""

from __future__ import annotations

from typing import Protocol

from sqlalchemy.orm import Session

from groundscribe.sources.models import Source, SourceRevision


class SourceWatcher(Protocol):
    def revision_read(self, session: Session, revision: SourceRevision) -> None:
        """Reading ``revision`` ended with a verdict on its text: it was read, or has none.

        Not told of a revision whose reading failed, which can be tried again.
        """

    def removed(self, session: Session, source: Source) -> None:
        """``source`` is about to be deleted, with its revisions."""

    def became_draft(self, session: Session, source: Source) -> None:
        """``source`` is no longer evidence: its role is now ``draft``."""

    def became_source(self, session: Session, source: Source) -> None:
        """``source`` is evidence again: its role is now ``source``."""


__all__ = ["SourceWatcher"]
