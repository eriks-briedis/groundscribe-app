"""Finding the factual assertions of an article that no claim covers yet.

The model is asked to copy each assertion out of the text. Nothing it returns
is used until it has been found again in the block it names, exactly and once:
a quotation that is not there is a rejected detection, never a claim.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass

from groundscribe.checking.limits import (
    DETECT_BLOCKS_PER_CALL,
    DETECT_CHARS_PER_CALL,
    MAX_NEW_CLAIMS_PER_CHECK,
    MIN_BLOCK_WORDS,
    MIN_QUOTE_WORDS,
)
from groundscribe.checking.schemas import DetectedClaim, DetectedClaims
from groundscribe.claims.hashing import claim_hash
from groundscribe.claims.models import PendingAnchor
from groundscribe.connections.targets import PreparedModel
from groundscribe.document import Block, Document, blocks, extract_annotations
from groundscribe.document.schema import TABLE_CELLS
from groundscribe.document.text import count_words
from groundscribe.document.utf16 import utf16_length, utf16_offset, utf16_slice
from groundscribe.provenance import models

DETECT_CLAIMS = "detect_claims"

#: Where each block already holds a claim, by block id: ranges in UTF-16 units.
Ranges = dict[str, list[tuple[int, int]]]


@dataclass(frozen=True)
class Proposal:
    """A factual assertion the model found, placed in its block.

    ``block_text`` is the block as the check read it: a proposal is only
    written if the block is still exactly that.
    """

    block_id: str
    start: int
    end: int
    quote: str
    block_text: str

    @property
    def anchor(self) -> PendingAnchor:
        return PendingAnchor(
            block_id=self.block_id, start=self.start, end=self.end, quote=self.quote
        )


@dataclass(frozen=True)
class Detection:
    proposals: tuple[Proposal, ...]
    #: Detections dropped for not being what they claimed to be.
    rejected: int
    #: More assertions may exist than the cap allows.
    capped: bool


def covered_ranges(
    document: Document, claim_ids: Collection[str], pending: Iterable[PendingAnchor]
) -> Ranges:
    """The text of ``document`` that a claim, or a proposal waiting to be marked, covers."""
    covered: Ranges = {}
    for annotation in extract_annotations(document):
        if annotation.kind == "claim" and annotation.id in claim_ids:
            covered.setdefault(annotation.block_id, []).append((annotation.start, annotation.end))
    texts = {block.id: block.text for block in blocks(document)}
    for anchor in pending:
        text = texts.get(anchor["block_id"])
        if text is not None and _holds(text, anchor):
            covered.setdefault(anchor["block_id"], []).append((anchor["start"], anchor["end"]))
    return covered


def overlaps(ranges: Iterable[tuple[int, int]], start: int, end: int) -> bool:
    return any(first < end and start < last for first, last in ranges)


def blocks_to_scan(document: Document, covered: Ranges) -> list[Block]:
    """The blocks worth sending: prose with room left in it for a new claim.

    Neither code nor the cells of a table is read: a cell holds a value, not an assertion.
    """
    return [
        block
        for block in blocks(document)
        if block.type != "codeBlock"
        and block.type not in TABLE_CELLS
        and count_words(_uncovered(block.text, covered.get(block.id, ()))) >= MIN_BLOCK_WORDS
    ]


def batches(scanned: Sequence[Block]) -> list[list[Block]]:
    """``scanned`` in the groups sent together, in order.

    A block longer than the limit is sent alone rather than cut.
    """
    groups: list[list[Block]] = []
    size = 0
    for block in scanned:
        if (
            not groups
            or len(groups[-1]) >= DETECT_BLOCKS_PER_CALL
            or size + len(block.text) > DETECT_CHARS_PER_CALL
        ):
            groups.append([])
            size = 0
        groups[-1].append(block)
        size += len(block.text)
    return groups


async def detect_claims(
    prepared: PreparedModel,
    operation: models.Operation,
    scanned: Sequence[Block],
    covered: Ranges,
    *,
    declined: Collection[str] = (),
    cancelled: Callable[[], bool],
) -> Detection:
    """Ask the model for the assertions of ``scanned``, a batch of blocks at a time.

    A passage whose words the writer already took out of the article as not being
    a claim (``declined``: the claim hashes of those sentences) is rejected.
    Stops when ``cancelled`` says so, and when the cap on new claims is reached.
    Raises :class:`~groundscribe.llm.generation.GenerationFailed`.
    """
    order = {block.id: number for number, block in enumerate(scanned)}
    taken: Ranges = {block_id: list(ranges) for block_id, ranges in covered.items()}
    found: list[Proposal] = []
    rejected = 0
    capped = False
    groups = batches(scanned)
    for number, group in enumerate(groups):
        if cancelled():
            break
        result = await prepared.generator.generate(
            operation,
            prepared.target,
            template_id=DETECT_CLAIMS,
            variables={"blocks": [{"id": block.id, "text": block.text} for block in group]},
            schema=DetectedClaims,
        )
        by_id = {block.id: block for block in group}
        accepted: list[Proposal] = []
        for item in result.value.claims:
            proposal = _accept(item, by_id, taken, declined)
            if proposal is None:
                rejected += 1
            else:
                accepted.append(proposal)
        found.extend(sorted(accepted, key=lambda p: (order[p.block_id], p.start)))
        if len(found) >= MAX_NEW_CLAIMS_PER_CHECK and number + 1 < len(groups):
            capped = True
            break
    capped = capped or len(found) > MAX_NEW_CLAIMS_PER_CHECK
    return Detection(tuple(found[:MAX_NEW_CLAIMS_PER_CHECK]), rejected, capped)


def _accept(
    item: DetectedClaim, by_id: dict[str, Block], taken: Ranges, declined: Collection[str]
) -> Proposal | None:
    """The proposal ``item`` stands for, or ``None`` if it is not an assertion of a block sent."""
    block = by_id.get(item.block_id)
    quote = item.quote.strip()
    if block is None or count_words(quote) < MIN_QUOTE_WORDS or claim_hash(quote) in declined:
        return None
    first = block.text.find(quote)
    if first < 0 or block.text.find(quote, first + 1) >= 0:
        return None
    start = utf16_offset(block.text, first)
    end = start + utf16_length(quote)
    if overlaps(taken.get(block.id, ()), start, end):
        return None
    taken.setdefault(block.id, []).append((start, end))
    return Proposal(block.id, start, end, quote, block.text)


def _holds(text: str, anchor: PendingAnchor) -> bool:
    """Whether ``text`` still has the anchor's quote where the anchor says."""
    if anchor["end"] > utf16_length(text):
        return False
    try:
        return utf16_slice(text, anchor["start"], anchor["end"]) == anchor["quote"]
    except ValueError:
        return False


def _uncovered(text: str, ranges: Iterable[tuple[int, int]]) -> str:
    """``text`` without the parts the ranges cover."""
    pieces: list[str] = []
    cursor = 0
    for start, end in sorted(ranges):
        if start > cursor:
            pieces.append(utf16_slice(text, cursor, start))
        cursor = max(cursor, end)
    pieces.append(utf16_slice(text, cursor, utf16_length(text)))
    return " ".join(pieces)


__all__ = [
    "DETECT_CLAIMS",
    "Detection",
    "Proposal",
    "Ranges",
    "batches",
    "blocks_to_scan",
    "covered_ranges",
    "detect_claims",
    "overlaps",
]
