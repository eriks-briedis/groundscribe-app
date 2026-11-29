"""The job that reads a source revision: bytes in, text and segments out.

Reading is CPU work on a file of the writer's choosing, so it runs in a thread
and in no transaction: the bytes are read in one short transaction and the
result is written in another. A file that cannot be read is not a failed job:
the revision records why, and the job completes.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from itertools import batched

from sqlalchemy import insert
from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.domain.enums import ArtifactType
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.jobs import schemas
from groundscribe.jobs.worker import JobContext, JobOutcome
from groundscribe.observability.logging import Correlation, event_logger
from groundscribe.sources.enums import RevisionStatus
from groundscribe.sources.errors import Unreadable
from groundscribe.sources.extract.result import Extraction
from groundscribe.sources.formats import extract
from groundscribe.sources.models import SourceRevision, SourceSegment
from groundscribe.sources.watching import SourceWatcher
from groundscribe.storage.blob_store import BlobStorage, content_hash
from groundscribe.storage.snapshot_store import SnapshotStore

EXTRACT_SOURCE = "extract_source"

COULD_NOT_PROCESS = "The file could not be processed."

#: Said of a revision whose job gave up, which the person can try again.
GAVE_UP = "The file could not be processed. Try again."

#: Segments written by one statement.
_INSERT_BATCH = 2000

_log = event_logger(__name__)


@dataclass(frozen=True)
class _Reading:
    status: RevisionStatus
    detail: str | None
    extraction: Extraction | None = None


async def extract_source(
    context: JobContext,
    *,
    blobs: BlobStorage,
    clock: Clock,
    watcher: SourceWatcher | None = None,
) -> JobOutcome:
    """Read the revision the job's payload names, and record what came of it.

    A revision that is gone by the time its text is ready (its source was
    deleted) is dropped without a word. The ``watcher``, if any, is told of a
    revision whose text was read or found to be missing, in the transaction that
    records it.
    """
    revision_id: str = context.job.payload["source_revision_id"]
    with context.transaction() as session:
        revision = session.get(SourceRevision, revision_id)
        if revision is None or revision.status is not RevisionStatus.PROCESSING:
            return JobOutcome(result={"discarded": True})
        file_name = revision.file_name
        original = session.get_one(ArtifactSnapshot, revision.original_snapshot_id)
        data = SnapshotStore(session, blobs).read(original)

    context.emit("source.extracting")
    reading = await _read(context, file_name, data)

    with context.transaction() as session:
        revision = session.get(SourceRevision, revision_id)
        if revision is None:
            return JobOutcome(result={"discarded": True})
        _record(session, SnapshotStore(session, blobs), revision, reading, clock)
        if watcher is not None and reading.status is not RevisionStatus.FAILED:
            watcher.revision_read(session, revision)
    context.emit("source.extracted", {"status": reading.status.value})
    return JobOutcome(result={"status": reading.status.value})


def fail_extraction(session: Session, job: schemas.Job) -> None:
    """Mark the revision of a job that failed for good as failed, so it can be retried.

    Not a revision that has moved on: one read since, or given a newer job.
    """
    revision = session.get(SourceRevision, job.payload["source_revision_id"])
    if (
        revision is None
        or revision.status is not RevisionStatus.PROCESSING
        or revision.job_id != job.id
    ):
        return
    revision.status = RevisionStatus.FAILED
    revision.status_detail = GAVE_UP
    revision.extracted_at = job.completed_at
    revision.job_id = None


async def _read(context: JobContext, file_name: str, data: bytes) -> _Reading:
    try:
        extraction = await asyncio.to_thread(extract, file_name, data)
    except Unreadable as refusal:
        return _Reading(RevisionStatus.UNREADABLE, str(refusal))
    except Exception as exc:
        # The exception and where it came from, never the file's content.
        _log.error(
            "source.extraction_failed",
            Correlation(
                user_id=context.job.user_id,
                project_id=context.job.project_id,
                job_id=context.job.id,
            ),
            exception=exc,
        )
        return _Reading(RevisionStatus.FAILED, COULD_NOT_PROCESS)
    return _Reading(RevisionStatus.READY, extraction.note, extraction)


def _record(
    session: Session,
    snapshots: SnapshotStore,
    revision: SourceRevision,
    reading: _Reading,
    clock: Clock,
) -> None:
    revision.status = reading.status
    revision.status_detail = reading.detail
    revision.extracted_at = clock()
    revision.job_id = None
    extraction = reading.extraction
    if extraction is None:
        return
    revision.locator_kind = extraction.locator_kind
    revision.segment_count = len(extraction.segments)
    revision.char_count = len(extraction.text)
    revision.text_snapshot_id = snapshots.write(
        artifact_type=ArtifactType.SOURCE_TEXT, content=extraction.text.encode("utf-8")
    ).id
    rows = (
        {
            "id": uuid.uuid4().hex,
            "revision_id": revision.id,
            "ordinal": ordinal,
            "kind": segment.kind,
            "text": segment.text,
            "text_hash": content_hash(segment.text.encode("utf-8")),
            "char_start": segment.char_start,
            "char_end": segment.char_end,
            "locator": segment.locator,
        }
        for ordinal, segment in enumerate(extraction.segments)
    )
    for batch in batched(rows, _INSERT_BATCH):
        session.execute(insert(SourceSegment), list(batch))


__all__ = ["COULD_NOT_PROCESS", "EXTRACT_SOURCE", "GAVE_UP", "extract_source", "fail_extraction"]
