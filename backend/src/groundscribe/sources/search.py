"""Finding the passages of a project's sources that a query is about.

Ranking is BM25 over words, computed here and not by the database, so it is the
same on SQLite and PostgreSQL. It reads the project's *current* revisions that
have been read, of sources that are evidence: a draft is never found.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.projects.models import Project
from groundscribe.sources.enums import RevisionStatus, SourceRole
from groundscribe.sources.models import Source, SourceRevision, SourceSegment

K1 = 1.5
B = 0.75

#: Letters and digits of any script, so "6" and "10" are words like any other.
_WORD = re.compile(r"\w+")


@dataclass(frozen=True)
class SegmentText:
    """A passage to rank: which source it is in, which segment, and its words."""

    source_id: str
    ordinal: int
    text: str


@dataclass(frozen=True)
class Hit:
    segment: SegmentText
    score: float


@dataclass(frozen=True)
class Found:
    """A hit with everything a result shows."""

    source: Source
    revision_ordinal: int
    segment: SourceSegment
    score: float


def rank(query: str, segments: Iterable[SegmentText]) -> list[Hit]:
    """The segments that hold a word of ``query``, best first.

    Ties go to the lower source id and then the earlier segment, so the same
    question always gets the same answer.
    """
    corpus = [(segment, Counter(_words(segment.text))) for segment in segments]
    terms = set(_words(query))
    containing = {term: sum(term in words for _, words in corpus) for term in terms}
    average = sum(sum(words.values()) for _, words in corpus) / max(len(corpus), 1)
    hits: list[Hit] = []
    for segment, words in corpus:
        length = sum(words.values())
        score = sum(
            _idf(len(corpus), containing[term])
            * words[term]
            * (K1 + 1)
            / (words[term] + K1 * (1 - B + B * length / average))
            for term in terms
            if words[term]
        )
        if score:
            hits.append(Hit(segment, score))
    return sorted(hits, key=lambda hit: (-hit.score, hit.segment.source_id, hit.segment.ordinal))


def search(session: Session, project: Project, query: str, *, limit: int) -> list[Found]:
    """The best ``limit`` passages of the project's sources for ``query``."""
    rows = session.execute(
        select(Source.id, SourceSegment.ordinal, SourceSegment.text)
        .join(SourceRevision, SourceRevision.id == Source.current_revision_id)
        .join(SourceSegment, SourceSegment.revision_id == SourceRevision.id)
        .where(
            Source.project_id == project.id,
            Source.role == SourceRole.SOURCE,
            SourceRevision.status == RevisionStatus.READY,
        )
    )
    hits = rank(query, (SegmentText(*row) for row in rows))[:limit]
    if not hits:
        return []
    found = session.execute(
        select(Source, SourceRevision)
        .join(SourceRevision, SourceRevision.id == Source.current_revision_id)
        .where(Source.id.in_({hit.segment.source_id for hit in hits}))
    )
    current = {source.id: (source, revision) for source, revision in found}
    segments = {
        (segment.revision_id, segment.ordinal): segment
        for segment in session.scalars(
            select(SourceSegment).where(
                SourceSegment.revision_id.in_({revision.id for _, revision in current.values()}),
                SourceSegment.ordinal.in_({hit.segment.ordinal for hit in hits}),
            )
        )
    }
    results = []
    for hit in hits:
        source, revision = current[hit.segment.source_id]
        segment = segments[(revision.id, hit.segment.ordinal)]
        results.append(Found(source, revision.ordinal, segment, hit.score))
    return results


def _words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def _idf(documents: int, containing: int) -> float:
    """How telling a word is: high when few segments hold it, never negative."""
    return math.log(1 + (documents - containing + 0.5) / (containing + 0.5))


__all__ = ["K1", "B", "Found", "Hit", "SegmentText", "rank", "search"]
