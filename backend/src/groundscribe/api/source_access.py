"""What the source routes share: the library, the shapes, and moving a file in and out.

Every route under ``/projects/{project_id}/sources`` starts with
:func:`~groundscribe.api.project_access.owned_project`, so a source of somebody
else's project is not found, whatever is asked of it.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import BinaryIO
from urllib.parse import quote

from fastapi import Response
from sqlalchemy.orm import Session

from groundscribe.api.source_schemas import (
    ArticleRef,
    SearchHit,
    SegmentOut,
    SourceDetail,
    SourceOut,
    SourceRef,
    SourceRevisionOut,
)
from groundscribe.app.runtime import Runtime
from groundscribe.claims.staleness import EvidenceWatcher
from groundscribe.projects.models import Article, Project
from groundscribe.projects.reliance import Reliance
from groundscribe.sources.errors import TooLarge
from groundscribe.sources.library import SourceLibrary
from groundscribe.sources.limits import MAX_UPLOAD_BYTES
from groundscribe.sources.models import Source, SourceRevision, SourceSegment
from groundscribe.sources.reading import SourceReader
from groundscribe.sources.search import Found
from groundscribe.sources.tables import SourceTable, SourceTables

_CHUNK = 1024 * 1024

_UNSAFE_IN_FALLBACK = re.compile(r"[^A-Za-z0-9._-]")


def source_library(session: Session, runtime: Runtime) -> SourceLibrary:
    """The sources, with the claims that rest on them told when one changes."""
    return SourceLibrary(
        session, runtime.blobs, clock=runtime.clock, watcher=EvidenceWatcher(runtime.clock)
    )


def resting_on(session: Session, runtime: Runtime, project: Project) -> dict[str, list[Article]]:
    """For each source of the project that an article rests on, those articles."""
    return Reliance(session, runtime.blobs).on_sources(project)


def source_reader(session: Session, runtime: Runtime) -> SourceReader:
    return SourceReader(session, runtime.blobs)


def newest_tables(
    session: Session, runtime: Runtime, source: Source
) -> tuple[int, list[SourceTable]] | None:
    """The ordinal of the source's newest revision that was read, and its tables; ``None`` if
    no revision of it was read."""
    tables = SourceTables(session, runtime.blobs)
    revision = tables.newest_read(source)
    return None if revision is None else (revision.ordinal, tables.of(source, revision))


def read_upload(file: BinaryIO) -> bytes:
    """The uploaded file's bytes, read in pieces and refused as soon as it is too large."""
    pieces: list[bytes] = []
    size = 0
    while piece := file.read(_CHUNK):
        size += len(piece)
        if size > MAX_UPLOAD_BYTES:
            raise TooLarge()
        pieces.append(piece)
    return b"".join(pieces)


def revision_out(revision: SourceRevision) -> SourceRevisionOut:
    return SourceRevisionOut.model_validate(revision)


def source_out(source: Source, current: SourceRevision) -> SourceOut:
    """The source with its current revision."""
    return SourceOut(
        id=source.id,
        name=source.name,
        origin=source.origin,
        media_type=source.media_type,
        role=source.role,
        created_at=source.created_at,
        updated_at=source.updated_at,
        revision=revision_out(current),
    )


def source_detail(
    source: Source,
    current: SourceRevision,
    revisions: list[SourceRevision],
    used_by: Sequence[Article],
) -> SourceDetail:
    """The source, every revision of it, and the articles that rest on it."""
    return SourceDetail(
        **source_out(source, current).model_dump(),
        revisions=[revision_out(revision) for revision in revisions],
        used_by=[ArticleRef(id=article.id, title=article.title) for article in used_by],
    )


def segment_out(segment: SourceSegment) -> SegmentOut:
    return SegmentOut.model_validate(segment)


def search_hit(found: Found) -> SearchHit:
    return SearchHit(
        source=SourceRef(id=found.source.id, name=found.source.name),
        revision_ordinal=found.revision_ordinal,
        segment=segment_out(found.segment),
        score=found.score,
    )


def download(data: bytes, file_name: str) -> Response:
    """The bytes as an attachment, never as something the browser may show.

    The name travels twice: percent-encoded for browsers that read ``filename*``
    (RFC 5987), and as plain ASCII for the rest.
    """
    fallback = _UNSAFE_IN_FALLBACK.sub("_", file_name)
    disposition = (
        f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(file_name, safe='')}"
    )
    return Response(
        content=data,
        media_type="application/octet-stream",
        headers={"Content-Disposition": disposition, "X-Content-Type-Options": "nosniff"},
    )


__all__ = [
    "download",
    "newest_tables",
    "read_upload",
    "revision_out",
    "search_hit",
    "segment_out",
    "source_detail",
    "source_library",
    "source_out",
    "source_reader",
]
