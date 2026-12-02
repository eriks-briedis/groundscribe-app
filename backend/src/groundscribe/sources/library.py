"""A project's sources: add, list, find, rename, replace, retry, delete.

Bound to a session; never commits. Reading a file is not done here: adding or
replacing one stores the bytes, records a revision that is ``processing`` and
queues the job that reads it (:mod:`groundscribe.sources.extraction_job`), all
in the caller's one transaction, so a revision is never left without its job.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from itertools import batched

from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.accounts.errors import InvalidInput, NotFound
from groundscribe.db import lock_row, serialise
from groundscribe.domain.enums import ArtifactType
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.jobs.queue import JobQueue
from groundscribe.observability.logging import Correlation, event_logger
from groundscribe.projects.models import Project
from groundscribe.sources import naming
from groundscribe.sources.enums import LocatorKind, RevisionStatus, SourceRole
from groundscribe.sources.errors import NotRetryable, SourceLimitReached
from groundscribe.sources.extraction_job import EXTRACT_SOURCE
from groundscribe.sources.formats import kind_of
from groundscribe.sources.limits import MAX_PASTED_CHARS, MAX_SOURCES_PER_PROJECT
from groundscribe.sources.models import Source, SourceRevision
from groundscribe.sources.origin import Origin
from groundscribe.sources.watching import SourceWatcher
from groundscribe.storage.blob_store import BlobStorage, content_hash
from groundscribe.storage.snapshot_store import SnapshotStore

#: How many rows one DELETE names, under every database's parameter limit.
_DELETE_BATCH = 500

#: Tries a job gets, so a database that was busy once does not strand a revision.
_EXTRACTION_ATTEMPTS = 3

_log = event_logger(__name__)


class SourceLibrary:
    """Sources as the owner of their project sees them."""

    def __init__(
        self,
        session: Session,
        blobs: BlobStorage,
        *,
        clock: Clock,
        watcher: SourceWatcher | None = None,
    ) -> None:
        self._watcher = watcher
        self._session = session
        self._snapshots = SnapshotStore(session, blobs)
        self._queue = JobQueue(session, clock=clock)
        self._clock = clock

    def add(
        self,
        project: Project,
        *,
        name: str,
        file_name: str,
        data: bytes,
        role: SourceRole,
        origin: Origin | None = None,
    ) -> Source:
        """A new source whose first revision holds ``data`` and is queued to be read.

        ``origin`` says where the original came from, when whoever brought it said.
        """
        # A rule about several rows: two uploads at once must not both pass it.
        serialise(self._session, f"sources:{project.id}")
        held = self._session.execute(
            select(func.count()).select_from(Source).where(Source.project_id == project.id)
        ).scalar_one()
        if held >= MAX_SOURCES_PER_PROJECT:
            raise SourceLimitReached()
        now = self._clock()
        source = Source(
            id=uuid.uuid4().hex,
            project_id=project.id,
            name=name,
            origin=None if origin is None else origin.location,
            media_type=kind_of(file_name).media_type,
            role=role,
            created_at=now,
            updated_at=now,
        )
        self._session.add(source)
        self._session.flush()
        revision = self._add_revision(project, source, 1, file_name, data, now, origin)
        _log.info("source.added", _about(project), source_id=source.id, size=revision.size_bytes)
        return source

    def paste(self, project: Project, *, name: str, text: str, role: SourceRole) -> Source:
        """A new source from pasted text, kept as a Markdown file called ``name``."""
        title = naming.title(name)
        if not text:
            raise InvalidInput("Paste some text first.", field="text")
        if len(text) > MAX_PASTED_CHARS:
            raise InvalidInput(
                f"Pasted text can be up to {MAX_PASTED_CHARS:,} characters long.", field="text"
            )
        return self.add(
            project,
            name=title,
            file_name=naming.file_name(f"{title}.md"),
            # A lone surrogate, which JSON allows and UTF-8 does not, becomes "?".
            data=text.encode("utf-8", errors="replace"),
            role=role,
        )

    def listing(self, project: Project) -> list[tuple[Source, SourceRevision]]:
        """The project's sources with their current revisions, oldest first."""
        rows = self._session.execute(
            select(Source, SourceRevision)
            .join(SourceRevision, SourceRevision.id == Source.current_revision_id)
            .where(Source.project_id == project.id)
            .order_by(Source.created_at, Source.id)
        )
        return [(source, revision) for source, revision in rows]

    def get(self, project: Project, source_id: str) -> Source:
        source = self._session.get(Source, source_id)
        if source is None or source.project_id != project.id:
            raise NotFound("No such source.")
        return source

    def current(self, source: Source) -> SourceRevision:
        return self._session.get_one(SourceRevision, source.current_revision_id)

    def revisions(self, source: Source) -> list[SourceRevision]:
        """Every revision of the source, newest first."""
        return list(
            self._session.scalars(
                select(SourceRevision)
                .where(SourceRevision.source_id == source.id)
                .order_by(SourceRevision.ordinal.desc())
            )
        )

    def revision(self, source: Source, ordinal: int) -> SourceRevision:
        found = self._session.scalars(
            select(SourceRevision).where(
                SourceRevision.source_id == source.id, SourceRevision.ordinal == ordinal
            )
        ).one_or_none()
        if found is None:
            raise NotFound("No such revision.")
        return found

    def update(self, source: Source, *, name: str | None, role: SourceRole | None) -> None:
        """Rename the source, or change what it is for."""
        if name is not None:
            source.name = naming.title(name)
        if role is not None:
            was = source.role
            source.role = role
            if self._watcher is not None and was is not role:
                if role is SourceRole.DRAFT:
                    self._watcher.became_draft(self._session, source)
                else:
                    self._watcher.became_source(self._session, source)
        source.updated_at = self._clock()

    def replace(
        self,
        project: Project,
        source: Source,
        *,
        file_name: str,
        data: bytes,
        name: str | None,
        origin: Origin | None = None,
    ) -> SourceRevision:
        """Add a revision holding ``data`` and make it the source's current one.

        The earlier revisions stay, and so do their text and segments. ``origin``
        says which version of the original this is; the source keeps the place it
        was first brought from.
        """
        # Two replacements at once would both take the next number. The project first, as
        # deleting it takes its row before its sources' (see ``projects.locks``).
        lock_row(self._session, project)
        lock_row(self._session, source)
        now = self._clock()
        if name is not None:
            source.name = naming.title(name)
        source.media_type = kind_of(file_name).media_type
        ordinal = self.current(source).ordinal + 1
        revision = self._add_revision(project, source, ordinal, file_name, data, now, origin)
        _log.info("source.replaced", _about(project), source_id=source.id, ordinal=ordinal)
        return revision

    def record_origin(self, source: Source, origin: Origin) -> None:
        """Keep what is newly said of where the current revision came from, adding no revision.

        For bytes that are already held: the place, if the source had none, and each of the
        revision, author and time the origin carries that differs from the revision's. Nothing
        is read again, so no claim that rests on the source goes out of date.
        """
        current = self.current(source)
        changed = False
        if source.origin is None and origin.location is not None:
            source.origin = origin.location
            changed = True
        for name, value in (
            ("origin_revision", origin.revision),
            ("origin_author", origin.author),
            ("origin_recorded_at", origin.recorded_at),
        ):
            if value is not None and getattr(current, name) != value:
                setattr(current, name, value)
                changed = True
        if changed:
            source.updated_at = self._clock()

    def retry(self, project: Project, source: Source) -> SourceRevision:
        """Read the current revision again, if reading it did not work.

        That includes one that says ``processing`` though no job is reading it.
        """
        revision = self.current(source)
        if revision.status is RevisionStatus.READY:
            raise NotRetryable("This source has been read. There is nothing to retry.")
        if revision.status is RevisionStatus.PROCESSING and self._is_being_read(revision):
            raise NotRetryable("This source is still being read.")
        revision.status = RevisionStatus.PROCESSING
        revision.status_detail = None
        self._queue_extraction(project, revision)
        return revision

    def _is_being_read(self, revision: SourceRevision) -> bool:
        """Whether a job that has yet to finish is reading ``revision``.

        A revision can stay ``processing`` behind a job that is gone or ended
        without saying so; nothing is reading that one, and waiting would be
        for ever.
        """
        job = None if revision.job_id is None else self._queue.get(revision.job_id)
        return job is not None and not job.status.is_terminal

    def delete(self, project: Project, source: Source) -> None:
        """Remove the source with its revisions and segments.

        The database removes the revisions with the source, and the segments
        with them; the watcher, if any, is told first. The snapshot rows go
        too; the bytes are content-addressed, may be shared, and stay.
        """
        if self._watcher is not None:
            self._watcher.removed(self._session, source)
        snapshots = snapshot_ids(self._session, Source.id == source.id)
        source_id = source.id
        self._session.delete(source)
        self._session.flush()
        for batch in batched(snapshots, _DELETE_BATCH):
            self._session.execute(delete(ArtifactSnapshot).where(ArtifactSnapshot.id.in_(batch)))
        _log.info("source.deleted", _about(project), source_id=source_id)

    def _add_revision(
        self,
        project: Project,
        source: Source,
        ordinal: int,
        file_name: str,
        data: bytes,
        now: datetime,
        origin: Origin | None,
    ) -> SourceRevision:
        snapshot = self._snapshots.write(artifact_type=ArtifactType.SOURCE_ORIGINAL, content=data)
        revision = SourceRevision(
            id=uuid.uuid4().hex,
            source_id=source.id,
            ordinal=ordinal,
            file_name=file_name,
            original_snapshot_id=snapshot.id,
            size_bytes=len(data),
            content_hash=content_hash(data),
            status=RevisionStatus.PROCESSING,
            locator_kind=LocatorKind.NONE,
            origin_revision=None if origin is None else origin.revision,
            origin_author=None if origin is None else origin.author,
            origin_recorded_at=None if origin is None else origin.recorded_at,
            created_at=now,
        )
        self._session.add(revision)
        self._session.flush()
        self._queue_extraction(project, revision)
        source.current_revision_id = revision.id
        source.updated_at = now
        return revision

    def _queue_extraction(self, project: Project, revision: SourceRevision) -> None:
        job = self._queue.enqueue(
            kind=EXTRACT_SOURCE,
            payload={"source_revision_id": revision.id},
            dedupe_key=f"extract:{revision.id}",
            user_id=project.user_id,
            project_id=project.id,
            max_attempts=_EXTRACTION_ATTEMPTS,
        )
        revision.job_id = job.id


def snapshot_ids(session: Session, *conditions: ColumnElement[bool]) -> set[str]:
    """The snapshots that hold the bytes and text of the revisions of the sources chosen."""
    rows = session.execute(
        select(SourceRevision.original_snapshot_id, SourceRevision.text_snapshot_id)
        .join(Source, Source.id == SourceRevision.source_id)
        .where(*conditions)
    )
    return {snapshot_id for row in rows for snapshot_id in row if snapshot_id}


def _about(project: Project) -> Correlation:
    return Correlation(user_id=project.user_id, project_id=project.id)


__all__ = ["SourceLibrary", "snapshot_ids"]
