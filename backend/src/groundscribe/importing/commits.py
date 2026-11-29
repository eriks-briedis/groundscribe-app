"""Committing a previewed batch: importing exactly the items that were staged.

The project may have changed in the hour since the preview (a source added,
replaced or deleted in the web app), so each item is judged again against the
project as it is now and the stored bytes are imported under that judgement.
Adding and replacing go through :class:`~groundscribe.sources.library.SourceLibrary`
and so queue the reading of the text and make the claims that rest on a changed
source out of date, exactly as in the web app.

The result is kept with the batch. Committing the same batch again returns it
and adds nothing, so a program that was not told whether its first call
arrived can safely send it again.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.accounts.errors import AccountError
from groundscribe.accounts.models import User
from groundscribe.accounts.ownership import load_owned
from groundscribe.db import lock_row, serialise
from groundscribe.importing.catalogue import Catalogue, Identity, decide
from groundscribe.importing.errors import PreviewGone
from groundscribe.importing.items import StagedItem
from groundscribe.importing.models import StagedImport
from groundscribe.importing.schemas import (
    CommitCounts,
    CommitItem,
    CommitResult,
    ImportResult,
    PreviewAction,
    ProjectRef,
)
from groundscribe.importing.staging import Staging
from groundscribe.observability.logging import Correlation, event_logger
from groundscribe.projects.models import Project
from groundscribe.sources.enums import SourceRole
from groundscribe.sources.library import SourceLibrary

_log = event_logger(__name__)


class ImportCommits:
    """Commits of previewed batches. Bound to a session; never commits it."""

    def __init__(
        self, session: Session, staging: Staging, library: SourceLibrary, *, clock: Clock
    ) -> None:
        self._session = session
        self._staging = staging
        self._library = library
        self._clock = clock

    def commit(self, user: User, import_id: str) -> ImportResult:
        """Import what ``import_id`` previewed, or return what its first commit did."""
        staged = self._session.get(StagedImport, import_id)
        if staged is None or staged.user_id != user.id or staged.expires_at <= self._clock():
            raise PreviewGone()
        # Two commits of one batch at once: the second waits, then finds the result.
        lock_row(self._session, staged)
        if staged.result is not None:
            return ImportResult.model_validate(staged.result)
        project = load_owned(self._session, Project, staged.project_id, owner=user, what="project")
        serialise(self._session, f"sources:{project.id}")
        catalogue = Catalogue(self._library.listing(project))
        claimed: set[str] = set()
        items = [StagedItem.model_validate(item) for item in staged.items]
        done = [self._import(project, catalogue, claimed, item) for item in items]
        result = _result(project, done)
        staged.result = result.model_dump(mode="json")
        staged.committed_at = self._clock()
        self._drop_bytes(staged, items)
        _log.info(
            "import.committed",
            Correlation(user_id=user.id, project_id=project.id),
            **result.counts.model_dump(),
        )
        return result

    def _import(
        self, project: Project, catalogue: Catalogue, claimed: set[str], item: StagedItem
    ) -> CommitItem:
        if item.action is PreviewAction.REJECTED:
            return _outcome(item, CommitResult.SKIPPED, reason=item.reason)
        assert item.snapshot_id is not None and item.content_hash is not None
        found = catalogue.find(Identity(item.origin, item.title), item.content_hash, claimed)
        action = decide(found, item.content_hash)
        if found is not None and action is PreviewAction.UNCHANGED:
            source, current = found
            # Nothing is read again and no claim goes stale, but what is now known of where
            # the bytes came from is kept: a newer commit, a place the source did not have.
            self._library.record_origin(source, item.where_from())
            return _outcome(item, CommitResult.UNCHANGED, source.id, current.ordinal)
        data = self._staging.read(item.snapshot_id)
        assert item.file_name is not None
        try:
            # A refusal rolls back what the item had written, and the others go on.
            with self._session.begin_nested():
                if found is None:
                    source = self._library.add(
                        project,
                        name=item.title,
                        file_name=item.file_name,
                        data=data,
                        role=SourceRole.SOURCE,
                        origin=item.where_from(),
                    )
                    result = CommitResult.ADDED
                else:
                    source = found[0]
                    self._library.replace(
                        project,
                        source,
                        file_name=item.file_name,
                        data=data,
                        name=None,
                        origin=item.where_from(),
                    )
                    result = CommitResult.UPDATED
                ordinal = self._library.current(source).ordinal
        except AccountError as refusal:
            return _outcome(item, CommitResult.FAILED, reason=str(refusal))
        return _outcome(item, result, source.id, ordinal)

    def _drop_bytes(self, staged: StagedImport, items: list[StagedItem]) -> None:
        """The batch is done: its bytes are in the sources, and are not kept a second time."""
        self._staging.release(item.snapshot_id for item in items if item.snapshot_id is not None)
        for item in items:
            item.snapshot_id = None
        staged.items = [item.model_dump(mode="json") for item in items]
        staged.staged_bytes = 0


def _outcome(
    item: StagedItem,
    result: CommitResult,
    source_id: str | None = None,
    revision: int | None = None,
    *,
    reason: str | None = None,
) -> CommitItem:
    return CommitItem(
        index=item.index,
        title=item.title,
        result=result,
        source_id=source_id,
        revision=revision,
        reason=reason,
    )


def _result(project: Project, done: list[CommitItem]) -> ImportResult:
    counts = CommitCounts(
        added=_count(done, CommitResult.ADDED),
        updated=_count(done, CommitResult.UPDATED),
        unchanged=_count(done, CommitResult.UNCHANGED),
        skipped=_count(done, CommitResult.SKIPPED),
        failed=_count(done, CommitResult.FAILED),
    )
    changed = counts.added + counts.updated
    notice = (
        f"Reading the text of {changed} {'source' if changed == 1 else 'sources'} has been "
        "queued. Call list_sources to see when their status is ready."
        if changed
        else "Nothing was added or changed, so nothing is being read."
    )
    return ImportResult(
        project=ProjectRef(id=project.id, title=project.title),
        items=done,
        counts=counts,
        notice=notice,
        url_path=f"/projects/{project.id}/sources",
    )


def _count(items: list[CommitItem], result: CommitResult) -> int:
    return sum(item.result is result for item in items)


__all__ = ["ImportCommits"]
