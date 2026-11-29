"""What the model is given for one group of comments. No model is asked.

For a group: the numbered instructions, the passage as Markdown, the article
around it with the passage marked in its place, and passages of the writer's
sources. The article is sent whole when it fits; otherwise the outline of its
headings goes with the blocks nearest the passage on either side. Source
passages are the ones already linked to claims inside the passage, then the best
word matches for the passage and the instructions, until the budget is full.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import chain
from typing import Any

from groundscribe.checking.limits import MAX_PASSAGE_CHARS
from groundscribe.checking.snapshot import ClaimView, Segment
from groundscribe.comments.limits import MAX_SUGGESTIONS_PER_GROUP
from groundscribe.document import Document, Piece, extract_pieces
from groundscribe.document.markdown import (
    block_markdown,
    marked_markdown,
    range_markdown,
)
from groundscribe.document.text import block_text, text_block_nodes
from groundscribe.document.utf16 import utf16_slice
from groundscribe.editing.limits import (
    MAX_ARTICLE_CHARS,
    MAX_OUTLINE_CHARS,
    MAX_PASSAGE_CHARS_IN_ALL,
    MAX_PASSAGES,
    MAX_SCOPE_CHARS,
)
from groundscribe.editing.scopes import Group, Scope
from groundscribe.sources.search import Bm25Index, SegmentText

#: What the passage is wrapped in, inside the article around it. ``<`` is always
#: escaped in the Markdown of the article, so these cannot be the article's own.
OPENING = "<passage>"
CLOSING = "</passage>"

_Place = tuple[str, int, int]


class ScopeTooLong(Exception):
    """The passage is too long to be rewritten in one answer."""


@dataclass(frozen=True)
class Shown:
    """A source passage as the model sees it, under a label."""

    label: str
    source_name: str
    location: str
    text: str
    #: The passage goes on beyond what is shown.
    cut: bool


@dataclass(frozen=True)
class Material:
    #: ``range`` or ``blocks``, as the scope of the group.
    kind: str
    instructions: tuple[str, ...]
    #: The passage as Markdown: what a proposal for it replaces.
    original: str
    #: The passage as plain text: what a proposal's target quotes.
    quote: str
    #: The article around the passage, as Markdown, with the passage marked.
    article: str
    #: The headings of what the article leaves out; empty when all of it is shown.
    outline: tuple[str, ...]
    cut_before: bool
    cut_after: bool
    passages: tuple[Shown, ...]

    def variables(self) -> dict[str, Any]:
        """What the prompt is written from."""
        return {
            "kind": self.kind,
            "instructions": list(self.instructions),
            "scope": self.original,
            "article": self.article,
            "outline": list(self.outline),
            "cut_before": self.cut_before,
            "cut_after": self.cut_after,
            "passages": [
                {
                    "label": passage.label,
                    "source": passage.source_name,
                    "location": passage.location,
                    "text": passage.text,
                    "cut": passage.cut,
                }
                for passage in self.passages
            ],
            "suggestions": MAX_SUGGESTIONS_PER_GROUP,
        }

    @property
    def supplied(self) -> list[str]:
        """The texts besides the passage that a figure of an answer may come from: the
        instructions and the source passages shown."""
        return [*self.instructions, *(passage.text for passage in self.passages)]


class Sources:
    """The passages of the sources, with their words counted once for every group."""

    def __init__(self, segments: Sequence[Segment]) -> None:
        self._index = Bm25Index(
            SegmentText(segment.source_id, segment.ordinal, segment.text) for segment in segments
        )
        self._by_place = {(segment.source_id, segment.ordinal): segment for segment in segments}

    def best(self, query: str, limit: int) -> list[Segment]:
        return [
            self._by_place[hit.segment.source_id, hit.segment.ordinal]
            for hit in self._index.rank(query, limit)
        ]


@dataclass(frozen=True)
class Article:
    """The article as a run reads it, prepared once for every group."""

    nodes: tuple[dict[str, Any], ...]
    position: dict[str, int]
    claims: tuple[ClaimView, ...]
    claim_pieces: dict[str, list[Piece]]
    sources: Sources

    @classmethod
    def read(
        cls, document: Document, claims: Sequence[ClaimView], segments: Sequence[Segment]
    ) -> Article:
        nodes = tuple(node for node, _depth in text_block_nodes(document))
        return cls(
            nodes=nodes,
            position={node["attrs"]["id"]: number for number, node in enumerate(nodes)},
            claims=tuple(claims),
            claim_pieces=extract_pieces(document, "claim"),
            sources=Sources(segments),
        )

    def texts(self) -> list[str]:
        return [block_text(node) for node in self.nodes]


def prepare(article: Article, group: Group) -> Material:
    """What the model is given for ``group``.

    Raises :class:`ScopeTooLong` when the passage is longer than one answer can rewrite.
    """
    scope = group.scope
    original, quote = _passage(article, scope)
    if len(original) > MAX_SCOPE_CHARS:
        raise ScopeTooLong()
    instructions = tuple(comment.body for comment in group.comments)
    text, outline, cut_before, cut_after = _surroundings(article, scope)
    return Material(
        kind="range" if scope.span is not None else "blocks",
        instructions=instructions,
        original=original,
        quote=quote,
        article=text,
        outline=outline,
        cut_before=cut_before,
        cut_after=cut_after,
        passages=_passages(article, group, f"{quote}\n{' '.join(instructions)}"),
    )


def _passage(article: Article, scope: Scope) -> tuple[str, str]:
    """The passage as Markdown and as plain text."""
    nodes = article.nodes[scope.first : scope.last + 1]
    if scope.span is not None:
        start, end = scope.span
        return range_markdown(nodes[0], start, end), utf16_slice(block_text(nodes[0]), start, end)
    markdown = [block_markdown(node) for node in nodes]
    return "\n\n".join(text for text in markdown if text), "\n\n".join(
        block_text(node) for node in nodes
    )


def _surroundings(article: Article, scope: Scope) -> tuple[str, tuple[str, ...], bool, bool]:
    """The article around the passage as Markdown, the outline of what is left out, and whether
    something is left out before and after."""
    marked = _marked_blocks(article, scope)
    first, last = scope.first, scope.last
    used = sum(len(marked[number]) for number in range(first, last + 1))
    everything = sum(len(text) for text in marked)
    if everything <= MAX_ARTICLE_CHARS:
        first, last = 0, len(marked) - 1
    else:
        first, last = _window(marked, first, last, used)
    shown = [text for text in marked[first : last + 1] if text]
    outline = _outline(article, first, last) if (first, last) != (0, len(marked) - 1) else ()
    return "\n\n".join(shown), outline, first > 0, last < len(marked) - 1


def _marked_blocks(article: Article, scope: Scope) -> list[str]:
    """The Markdown of every block, with the passage wrapped in its tags."""
    marked = [block_markdown(node) for node in article.nodes]
    if scope.span is not None:
        marked[scope.first] = marked_markdown(
            article.nodes[scope.first], scope.span[0], scope.span[1], OPENING, CLOSING
        )
        return marked
    marked[scope.first] = f"{OPENING}\n{marked[scope.first]}"
    marked[scope.last] = f"{marked[scope.last]}\n{CLOSING}"
    return marked


def _window(marked: list[str], first: int, last: int, used: int) -> tuple[int, int]:
    """The blocks to show: the passage, and the blocks nearest it on either side that fit."""
    while True:
        grown = False
        if first > 0 and used + len(marked[first - 1]) <= MAX_ARTICLE_CHARS:
            first -= 1
            used += len(marked[first])
            grown = True
        if last < len(marked) - 1 and used + len(marked[last + 1]) <= MAX_ARTICLE_CHARS:
            last += 1
            used += len(marked[last])
            grown = True
        if not grown:
            return first, last


def _outline(article: Article, first: int, last: int) -> tuple[str, ...]:
    """The headings of the blocks outside ``first`` to ``last``, until their room is used."""
    headings: list[str] = []
    used = 0
    for number, node in enumerate(article.nodes):
        if node["type"] != "heading" or first <= number <= last:
            continue
        line = block_markdown(node)
        if used + len(line) > MAX_OUTLINE_CHARS:
            break
        headings.append(line)
        used += len(line)
    return tuple(headings)


def _passages(article: Article, group: Group, query: str) -> tuple[Shown, ...]:
    """Source passages for the group: those linked to its claims, then the best word matches."""
    chosen: dict[_Place, Segment] = {}
    for segment in chain(
        _linked_in(article, group.scope), article.sources.best(query, MAX_PASSAGES)
    ):
        chosen.setdefault((segment.source_id, segment.revision_ordinal, segment.ordinal), segment)
    shown: list[Shown] = []
    used = 0
    for segment in chosen.values():
        text = segment.text[:MAX_PASSAGE_CHARS]
        if len(shown) >= MAX_PASSAGES or used + len(text) > MAX_PASSAGE_CHARS_IN_ALL:
            break
        used += len(text)
        shown.append(
            Shown(
                label=f"P{len(shown) + 1}",
                source_name=segment.source_name,
                location=segment.location,
                text=text,
                cut=len(segment.text) > MAX_PASSAGE_CHARS,
            )
        )
    return tuple(shown)


def _linked_in(article: Article, scope: Scope) -> list[Segment]:
    """The passages linked to the claims whose text lies inside the scope, in article order."""
    inside = [
        (min(_where(piece, article) for piece in pieces), claim)
        for claim in article.claims
        if (pieces := _pieces_in(article, claim, scope))
    ]
    return [
        segment
        for _, claim in sorted(inside, key=lambda found: found[0])
        for segment in claim.linked
    ]


def _pieces_in(article: Article, claim: ClaimView, scope: Scope) -> list[Piece]:
    return [
        piece
        for piece in article.claim_pieces.get(claim.id, ())
        if _touches(scope, article.position[piece.block_id], piece)
    ]


def _touches(scope: Scope, block: int, piece: Piece) -> bool:
    if not scope.first <= block <= scope.last:
        return False
    if scope.span is None:
        return True
    return scope.span[0] < piece.end and piece.start < scope.span[1]


def _where(piece: Piece, article: Article) -> tuple[int, int]:
    return article.position[piece.block_id], piece.start


__all__ = [
    "CLOSING",
    "OPENING",
    "Article",
    "Material",
    "ScopeTooLong",
    "Shown",
    "Sources",
    "prepare",
]
