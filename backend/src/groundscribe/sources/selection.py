"""Choosing the source text a model is shown, within a budget. No model is asked.

Everything is sent when it fits. When it does not, the passages that share the
most words with what the writer asked for are taken until the budget is full,
and the rest of the budget goes to the openings of the sources. A draft and a
revision of an article are shown their sources by the same rule.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import chain, zip_longest

from groundscribe.sources.passages import Passage
from groundscribe.sources.search import SegmentText, rank

#: Characters of source text sent with one request.
MAX_SOURCE_CHARS = 60_000

#: Stands where passages of a source were left out.
GAP = "[…]"

_Place = tuple[str, int]


@dataclass(frozen=True)
class SourceText:
    """What is sent of one source: its name and the passages chosen, in order."""

    name: str
    text: str


@dataclass(frozen=True)
class SourceSelection:
    """The source text a request carries."""

    #: In the order the sources were added; none when there are no sources.
    sources: tuple[SourceText, ...]
    #: Not all of the text of the sources fitted.
    cut: bool

    @property
    def sources_used(self) -> int:
        return len(self.sources)


def choose_sources(passages: Sequence[Passage], query: str) -> SourceSelection:
    """The text to send, from every passage of the sources; ``query`` says what matters."""
    cut = sum(len(passage.text) for passage in passages) > MAX_SOURCE_CHARS
    chosen = _best(passages, query) if cut else passages
    return SourceSelection(_texts(passages, chosen), cut)


def _best(passages: Sequence[Passage], query: str) -> list[Passage]:
    """The passages that fit the budget, the best word matches first, then the openings."""
    by_place = {_place(passage): passage for passage in passages}
    hits = rank(query, (SegmentText(p.source_id, p.ordinal, p.text) for p in passages))
    ranked = (by_place[hit.segment.source_id, hit.segment.ordinal] for hit in hits)
    taken: set[_Place] = set()
    used = 0
    for passage in chain(ranked, _openings_first(passages)):
        if _place(passage) in taken or used + len(passage.text) > MAX_SOURCE_CHARS:
            continue
        taken.add(_place(passage))
        used += len(passage.text)
    return [passage for passage in passages if _place(passage) in taken]


def _openings_first(passages: Sequence[Passage]) -> list[Passage]:
    """The first passage of each source, then the second of each, and so on."""
    return [
        passage
        for row in zip_longest(*_by_source(passages).values())
        for passage in row
        if passage is not None
    ]


def _texts(passages: Sequence[Passage], chosen: Sequence[Passage]) -> tuple[SourceText, ...]:
    """The chosen passages grouped by source, with a gap marked where passages were left out."""
    kept = {_place(passage) for passage in chosen}
    texts: list[SourceText] = []
    for held in _by_source(passages).values():
        pieces: list[str] = []
        skipped = False
        for passage in held:
            if _place(passage) not in kept:
                skipped = True
                continue
            if skipped:
                pieces.append(GAP)
                skipped = False
            pieces.append(passage.text)
        if pieces:
            if skipped:
                pieces.append(GAP)
            texts.append(SourceText(held[0].source_name, "\n\n".join(pieces)))
    return tuple(texts)


def _by_source(passages: Sequence[Passage]) -> dict[str, list[Passage]]:
    grouped: dict[str, list[Passage]] = {}
    for passage in passages:
        grouped.setdefault(passage.source_id, []).append(passage)
    return grouped


def _place(passage: Passage) -> _Place:
    return passage.source_id, passage.ordinal


__all__ = ["GAP", "MAX_SOURCE_CHARS", "SourceSelection", "SourceText", "choose_sources"]
