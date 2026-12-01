"""What the model is given for one group of comments. No model is asked.

For a group: the numbered instructions, the passage as Markdown, the article
around it with the passage marked in its place, and passages of the writer's
sources. The article is sent whole when it fits; otherwise the outline of its
headings goes with the blocks nearest the passage on either side. Source
passages are the ones already linked to claims inside the passage, then the best
word matches for the passage and the instructions, until the budget is full.

What the article and the sources quote is defused (see
:mod:`groundscribe.prompts.delimiters`) so that none of it passes for the
prompt's own tags.

A table is shown in the article as a pipe table, whole, and is never a passage: a comment
on a cell, or on text that runs through a table, is told that tables are changed by hand.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import chain
from typing import Any

from groundscribe.checking.limits import MAX_PASSAGE_CHARS
from groundscribe.checking.snapshot import ClaimView, Segment
from groundscribe.comments.limits import MAX_SUGGESTIONS_PER_GROUP
from groundscribe.document import Document, Piece, extract_pieces, sibling_runs, table_nodes
from groundscribe.document.markdown import (
    block_markdown,
    marked_markdown,
    range_markdown,
    table_markdown,
)
from groundscribe.document.schema import TABLE_CELLS
from groundscribe.document.text import block_text, text_block_nodes
from groundscribe.document.utf16 import utf16_length, utf16_slice
from groundscribe.editing.errors import IN_A_TABLE, INSTRUCTIONS_TOO_LONG, TOO_LONG
from groundscribe.editing.limits import (
    MAX_ARTICLE_CHARS,
    MAX_INSTRUCTIONS_CHARS,
    MAX_OUTLINE_CHARS,
    MAX_PASSAGE_CHARS_IN_ALL,
    MAX_PASSAGES,
    MAX_SCOPE_CHARS,
)
from groundscribe.editing.scopes import Group, Scope
from groundscribe.prompts.delimiters import attribute, defuse
from groundscribe.sources.search import Bm25Index, SegmentText

#: What the passage is wrapped in, inside the article around it. The article's own
#: ``<passage>`` and ``</passage>`` are defused, whatever the Markdown does with ``<``.
OPENING = "<passage>"
CLOSING = "</passage>"

#: The tags of the prompt that what the article and the sources quote could fake.
PROMPT_TAGS = ("passage", "scope", "source")

_Place = tuple[str, int, int]

#: Spaces, which the web app keeps at the edge of a range. Other whitespace is the passage's.
_SPACES_AT_START = re.compile(r" +")
_SPACES_AT_END = re.compile(r" +\Z")


class Unanswerable(Exception):
    """The passage cannot be sent to the model; ``sentence`` is what the comments are told."""

    def __init__(self, sentence: str) -> None:
        super().__init__(sentence)
        self.sentence = sentence


class ScopeTooLong(Unanswerable):
    """The passage, or the block that holds it, is too long to be rewritten in one answer."""

    def __init__(self) -> None:
        super().__init__(TOO_LONG)


class InATable(Unanswerable):
    """The passage is in a table, or runs through one. Tables are changed by hand."""

    def __init__(self) -> None:
        super().__init__(IN_A_TABLE)


class InstructionsTooLong(Unanswerable):
    """The comments of the group say more than one request can carry."""

    def __init__(self) -> None:
        super().__init__(INSTRUCTIONS_TOO_LONG)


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
    #: ``range`` (inline Markdown inside one block), ``code`` (raw text inside a code block) or
    #: ``blocks`` (whole blocks), as the scope of the group.
    kind: str
    instructions: tuple[str, ...]
    #: The passage as Markdown, or for code as raw text: what a proposal for it replaces.
    original: str
    #: The passage as plain text: what a proposal's target quotes.
    quote: str
    #: The passage as the model is shown it. For a range that is ``original`` without the
    #: spaces at either end, which the code keeps; otherwise it is ``original``.
    passage: str
    #: The spaces at the start and at the end of a range, which a replacement keeps.
    lead: str
    trail: str
    #: Blocks that are not adjacent siblings (list items, a paragraph and a list): the
    #: replacement must have one block for each.
    in_place: bool
    #: How many blocks the passage is; 0 for a range.
    block_count: int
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
            "in_place": self.in_place,
            "block_count": self.block_count,
            "instructions": list(self.instructions),
            "scope": defuse(self.passage, *PROMPT_TAGS),
            "article": self.article,
            "outline": list(self.outline),
            "cut_before": self.cut_before,
            "cut_after": self.cut_after,
            "passages": [
                {
                    "label": passage.label,
                    "source": attribute(passage.source_name),
                    "location": attribute(passage.location),
                    "text": defuse(passage.text, *PROMPT_TAGS),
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
    #: Where each block's run of adjacent siblings starts, as :func:`sibling_runs` gives it.
    runs: tuple[int, ...]
    #: Each table as a pipe table, by the position of its first cell.
    tables: dict[int, str]
    claims: tuple[ClaimView, ...]
    claim_pieces: dict[str, list[Piece]]
    sources: Sources

    @classmethod
    def read(
        cls, document: Document, claims: Sequence[ClaimView], segments: Sequence[Segment]
    ) -> Article:
        nodes = tuple(node for node, _depth in text_block_nodes(document))
        position = {node["attrs"]["id"]: number for number, node in enumerate(nodes)}
        return cls(
            nodes=nodes,
            position=position,
            runs=tuple(sibling_runs(document)),
            tables={
                position[table["content"][0]["content"][0]["attrs"]["id"]]: table_markdown(table)
                for table in table_nodes(document)
            },
            claims=tuple(claims),
            claim_pieces=extract_pieces(document, "claim"),
            sources=Sources(segments),
        )

    def texts(self) -> list[str]:
        return [block_text(node) for node in self.nodes]

    def markdown(self) -> list[str]:
        """Each block of the article as Markdown, as the model is shown it.

        A table is written whole where its first cell is, and its other cells write nothing.
        """
        return [
            self.tables.get(number, "") if node["type"] in TABLE_CELLS else block_markdown(node)
            for number, node in enumerate(self.nodes)
        ]

    def in_a_table(self, scope: Scope) -> bool:
        """Whether the scope has a table cell among its blocks."""
        return any(node["type"] in TABLE_CELLS for node in self.nodes[scope.first : scope.last + 1])


def prepare(article: Article, group: Group) -> Material:
    """What the model is given for ``group``.

    Raises :class:`Unanswerable`: :class:`ScopeTooLong` when the passage, or the block
    that holds it, is longer than one answer can rewrite or be read with, and
    :class:`InstructionsTooLong` when the comments say too much.
    """
    scope = group.scope
    instructions = tuple(comment.body for comment in group.comments)
    if sum(len(instruction) for instruction in instructions) > MAX_INSTRUCTIONS_CHARS:
        raise InstructionsTooLong()
    if article.in_a_table(scope):
        raise InATable()
    passage = passage_of(article, scope)
    if len(passage.original) > MAX_SCOPE_CHARS:
        raise ScopeTooLong()
    text, outline, cut_before, cut_after = _surroundings(article, scope)
    return Material(
        kind=passage.kind,
        instructions=instructions,
        original=passage.original,
        quote=passage.quote,
        passage=passage.shown,
        lead=passage.lead,
        trail=passage.trail,
        in_place=passage.in_place,
        block_count=0 if scope.span is not None else scope.last - scope.first + 1,
        article=text,
        outline=outline,
        cut_before=cut_before,
        cut_after=cut_after,
        passages=_passages(article, group, f"{passage.quote}\n{' '.join(instructions)}"),
    )


@dataclass(frozen=True)
class Passage:
    """A passage of the article, as the run reads and shows it."""

    kind: str
    original: str
    quote: str
    shown: str
    lead: str = ""
    trail: str = ""
    in_place: bool = False


def passage_of(article: Article, scope: Scope) -> Passage:
    """The passage as Markdown, as plain text and as the model is shown it."""
    nodes = article.nodes[scope.first : scope.last + 1]
    if scope.span is None:
        markdown = [block_markdown(node) for node in nodes]
        original = "\n\n".join(text for text in markdown if text)
        quote = "\n\n".join(block_text(node) for node in nodes)
        in_place = article.runs[scope.first] != article.runs[scope.last]
        return Passage("blocks", original, quote, original, in_place=in_place)
    node = nodes[0]
    start, end = scope.span
    quote = utf16_slice(block_text(node), start, end)
    if node["type"] == "codeBlock":
        return Passage("code", quote, quote, quote)
    lead, trail = _edges(quote)
    core = range_markdown(node, start + utf16_length(lead), end - utf16_length(trail))
    return Passage("range", range_markdown(node, start, end), quote, core, lead, trail)


def _edges(text: str) -> tuple[str, str]:
    """The spaces at the start and at the end of ``text``.

    They are the writer's, and whatever the model writes goes between them: the
    model is shown the passage without them and the code puts them back, as they
    are, in the Markdown it stores.
    """
    if not text.strip():
        return "", ""
    lead = _SPACES_AT_START.match(text)
    trail = _SPACES_AT_END.search(text)
    return (lead.group() if lead else ""), (trail.group() if trail else "")


def _surroundings(article: Article, scope: Scope) -> tuple[str, tuple[str, ...], bool, bool]:
    """The article around the passage as Markdown, the outline of what is left out, and whether
    something is left out before and after.

    Raises :class:`ScopeTooLong` when the blocks that hold the passage are more than the
    article's room, which they are not given the room of the blocks around them.
    """
    marked = _marked_blocks(article, scope)
    first, last = scope.first, scope.last
    used = sum(len(marked[number]) for number in range(first, last + 1))
    if used > MAX_ARTICLE_CHARS:
        raise ScopeTooLong()
    everything = sum(len(text) for text in marked)
    if everything <= MAX_ARTICLE_CHARS:
        first, last = 0, len(marked) - 1
    else:
        first, last = _window(marked, first, last, used)
    shown = [text for text in marked[first : last + 1] if text]
    outline = _outline(article, first, last) if (first, last) != (0, len(marked) - 1) else ()
    return "\n\n".join(shown), outline, first > 0, last < len(marked) - 1


def _marked_blocks(article: Article, scope: Scope) -> list[str]:
    """The Markdown of every block, defused, with the passage wrapped in its tags."""
    marked = [defuse(markdown, *PROMPT_TAGS) for markdown in article.markdown()]
    if scope.span is not None:
        marked[scope.first] = _marked_range(article.nodes[scope.first], scope.span)
        return marked
    marked[scope.first] = f"{OPENING}\n{marked[scope.first]}"
    marked[scope.last] = f"{marked[scope.last]}\n{CLOSING}"
    return marked


def _marked_range(node: dict[str, Any], span: tuple[int, int]) -> str:
    """The block with the range wrapped in the tags. They are written as a token nothing
    else can contain, so that defusing the block does not touch them."""
    token = uuid.uuid4().hex
    opening, closing = f"{token}o", f"{token}c"
    block = defuse(marked_markdown(node, span[0], span[1], opening, closing), *PROMPT_TAGS)
    return block.replace(opening, OPENING).replace(closing, CLOSING)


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
    "PROMPT_TAGS",
    "Article",
    "InATable",
    "InstructionsTooLong",
    "Material",
    "Passage",
    "ScopeTooLong",
    "Shown",
    "Sources",
    "Unanswerable",
    "passage_of",
    "prepare",
]
