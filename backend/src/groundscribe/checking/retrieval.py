"""Which passages of the sources each claim is judged against. No model is asked.

Passages already linked to a claim (and still as they were) come first, so a
writer's own citation is always weighed; then the best word matches in all the
sources. A claim nothing matches is not worth a model call: no passage in the
sources mentions it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import chain

from groundscribe.checking.detection import Proposal
from groundscribe.checking.limits import CANDIDATES_PER_CLAIM, MAX_CANDIDATES
from groundscribe.checking.snapshot import ClaimView, Segment
from groundscribe.sources.search import Bm25Index, SegmentText


@dataclass(frozen=True)
class Subject:
    """Something to judge: a claim of the article, or a proposal for a new one."""

    text: str
    claim: ClaimView | None
    proposal: Proposal | None
    #: At most ``MAX_CANDIDATES``, linked passages first and then best match first.
    candidates: tuple[Segment, ...]


def retrieve(
    claims: Sequence[ClaimView], proposals: Sequence[Proposal], segments: Sequence[Segment]
) -> list[Subject]:
    """The claims and proposals, each with the passages it is to be judged against."""
    # Built once: every claim of the check is ranked against the same passages.
    index = Bm25Index(
        SegmentText(segment.source_id, segment.ordinal, segment.text) for segment in segments
    )
    by_place = {(segment.source_id, segment.ordinal): segment for segment in segments}

    def candidates(text: str, linked: Sequence[Segment]) -> tuple[Segment, ...]:
        matches = (
            by_place[hit.segment.source_id, hit.segment.ordinal]
            for hit in index.rank(text, CANDIDATES_PER_CLAIM)
        )
        unique: dict[tuple[str, int, int], Segment] = {}
        for segment in chain(linked, matches):
            unique.setdefault(
                (segment.source_id, segment.revision_ordinal, segment.ordinal), segment
            )
        return tuple(unique.values())[:MAX_CANDIDATES]

    return [
        *(
            Subject(claim.text, claim, None, candidates(claim.text, claim.linked))
            for claim in claims
        ),
        *(Subject(p.quote, None, p, candidates(p.quote, ())) for p in proposals),
    ]


__all__ = ["Subject", "retrieve"]
