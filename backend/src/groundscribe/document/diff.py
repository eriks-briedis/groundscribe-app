"""What changed between two documents, block by block and word by word.

Blocks are paired by id first: the editor keeps a block's id through every
edit, so the same id is the same block however much its text changed. Blocks
left over are paired by their text, which covers a document whose ids were
assigned afresh (an import, a paste). A pair whose text differs is compared
word by word.

The cost is bounded. Above :data:`WORD_DIFF_MAX_CHARS` of text the comparison
stops at whole blocks, and says so in ``granularity``.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from dataclasses import dataclass
from difflib import SequenceMatcher
from enum import StrEnum

from groundscribe.document.canonical import Document
from groundscribe.document.text import Block, blocks, count_words

#: Combined text of both documents above which blocks are not compared word by word.
WORD_DIFF_MAX_CHARS = 200_000

#: How many pairs of leftover blocks may be compared for similarity.
SIMILARITY_MAX_PAIRS = 10_000

#: How alike the words of two blocks without a common id must be for them to
#: count as one block, edited.
SIMILARITY_THRESHOLD = 0.6

# A word, a run of whitespace, or one other character.
_TOKEN = re.compile(r"\w+|\s+|[^\w\s]")
# Spaces and full stops are in every block, so likeness is judged on words alone.
_WORD = re.compile(r"\w+")


class Change(StrEnum):
    UNCHANGED = "unchanged"
    ADDED = "added"
    REMOVED = "removed"
    CHANGED = "changed"
    #: In a different place relative to the blocks around it. Its segments
    #: still show any edit made to it.
    MOVED = "moved"


class Op(StrEnum):
    EQUAL = "equal"
    INSERT = "insert"
    DELETE = "delete"


class Granularity(StrEnum):
    WORD = "word"
    BLOCK = "block"


@dataclass(frozen=True)
class Segment:
    op: Op
    text: str


@dataclass(frozen=True)
class BlockDiff:
    """One block of either document. ``block_id`` and ``block_type`` are the
    newer document's, or the older one's for a block that was removed."""

    change: Change
    block_type: str
    block_id: str
    segments: tuple[Segment, ...]


@dataclass(frozen=True)
class DocumentDiff:
    granularity: Granularity
    words_added: int
    words_removed: int
    blocks: tuple[BlockDiff, ...]


def diff(old: Document, new: Document) -> DocumentDiff:
    """How ``new`` differs from ``old``, in the order of ``new``.

    A removed block appears after the block it used to follow.
    """
    before, after = blocks(old), blocks(new)
    size = sum(len(block.text) for block in (*before, *after))
    granularity = Granularity.WORD if size <= WORD_DIFF_MAX_CHARS else Granularity.BLOCK
    pairs = _paired(before, after, by_similarity=granularity is Granularity.WORD)
    moved = _out_of_order(pairs)

    removed_after = _removed_by_anchor(len(before), pairs, moved)
    entries = [_removed(before[index]) for index in removed_after.get(None, ())]
    for position, block in enumerate(after):
        was = pairs.get(position)
        if was is None:
            entries.append(_added(block))
        else:
            entries.append(_matched(before[was], block, position in moved, granularity))
        entries.extend(_removed(before[index]) for index in removed_after.get(position, ()))

    return DocumentDiff(
        granularity=granularity,
        words_added=_words(entries, Op.INSERT),
        words_removed=_words(entries, Op.DELETE),
        blocks=tuple(entries),
    )


def _paired(before: list[Block], after: list[Block], *, by_similarity: bool) -> dict[int, int]:
    """Which block of ``before`` each block of ``after`` continues, by position."""
    pairs: dict[int, int] = {}
    position_of_id = {block.id: index for index, block in enumerate(before)}
    for position, block in enumerate(after):
        if block.id in position_of_id:
            pairs[position] = position_of_id[block.id]

    taken = set(pairs.values())
    spare_old = [index for index in range(len(before)) if index not in taken]
    spare_new = [position for position in range(len(after)) if position not in pairs]

    # Identical text is the same block under a new id.
    by_text: dict[str, list[int]] = {}
    for index in reversed(spare_old):
        by_text.setdefault(before[index].text, []).append(index)
    for position in spare_new:
        same = by_text.get(after[position].text)
        if same:
            pairs[position] = same.pop()

    taken = set(pairs.values())
    spare_old = [index for index in spare_old if index not in taken]
    spare_new = [position for position in spare_new if position not in pairs]
    if by_similarity and len(spare_old) * len(spare_new) <= SIMILARITY_MAX_PAIRS:
        old_words = {index: _WORD.findall(before[index].text) for index in spare_old}
        for position in spare_new:
            words = _WORD.findall(after[position].text)
            # Two blocks without a word between them are not alike, just empty.
            closest = _closest(words, old_words) if words else None
            if closest is not None:
                pairs[position] = closest
                del old_words[closest]
    return pairs


def _closest(words: list[str], candidates: dict[int, list[str]]) -> int | None:
    """The candidate most like ``words``, if any is alike enough."""
    matcher = SequenceMatcher(None, autojunk=False)
    matcher.set_seq2(words)
    best, best_ratio = None, SIMILARITY_THRESHOLD
    for index, candidate in candidates.items():
        matcher.set_seq1(candidate)
        # The cheap upper bounds first: most candidates are nothing alike.
        if matcher.real_quick_ratio() < best_ratio or matcher.quick_ratio() < best_ratio:
            continue
        ratio = matcher.ratio()
        if ratio >= best_ratio and (best is None or ratio > best_ratio):
            best, best_ratio = index, ratio
    return best


def _out_of_order(pairs: dict[int, int]) -> set[int]:
    """The paired blocks that changed place.

    The longest run of pairs still in their old order stayed put; every other
    pair moved. That names the fewest blocks as moved.
    """
    positions = sorted(pairs)
    tails: list[int] = []
    tail_positions: list[int] = []
    previous: dict[int, int | None] = {}
    for position in positions:
        slot = bisect_left(tails, pairs[position])
        if slot == len(tails):
            tails.append(pairs[position])
            tail_positions.append(position)
        else:
            tails[slot] = pairs[position]
            tail_positions[slot] = position
        previous[position] = tail_positions[slot - 1] if slot else None

    in_place: set[int] = set()
    cursor = tail_positions[-1] if tail_positions else None
    while cursor is not None:
        in_place.add(cursor)
        cursor = previous[cursor]
    return set(positions) - in_place


def _removed_by_anchor(
    old_count: int, pairs: dict[int, int], moved: set[int]
) -> dict[int | None, list[int]]:
    """Each removed block, under the new position of the block it used to follow.

    Only a block that stayed in place can be followed; ``None`` holds the
    blocks removed from before the first of those.
    """
    new_position = {was: position for position, was in pairs.items()}
    anchored: dict[int | None, list[int]] = {}
    anchor: int | None = None
    for index in range(old_count):
        position = new_position.get(index)
        if position is None:
            anchored.setdefault(anchor, []).append(index)
        elif position not in moved:
            anchor = position
    return anchored


def _added(block: Block) -> BlockDiff:
    return BlockDiff(Change.ADDED, block.type, block.id, _whole(Op.INSERT, block.text))


def _removed(block: Block) -> BlockDiff:
    return BlockDiff(Change.REMOVED, block.type, block.id, _whole(Op.DELETE, block.text))


def _matched(old: Block, new: Block, moved: bool, granularity: Granularity) -> BlockDiff:
    if moved:
        change = Change.MOVED
    elif (old.text, old.type) == (new.text, new.type):
        change = Change.UNCHANGED
    else:
        change = Change.CHANGED
    return BlockDiff(change, new.type, new.id, _segments(old.text, new.text, granularity))


def _whole(op: Op, text: str) -> tuple[Segment, ...]:
    return (Segment(op, text),) if text else ()


def _segments(old: str, new: str, granularity: Granularity) -> tuple[Segment, ...]:
    if old == new:
        return _whole(Op.EQUAL, new)
    if granularity is Granularity.BLOCK:
        return (*_whole(Op.DELETE, old), *_whole(Op.INSERT, new))
    old_tokens, new_tokens = _TOKEN.findall(old), _TOKEN.findall(new)
    matcher = SequenceMatcher(None, old_tokens, new_tokens, autojunk=False)
    pieces: list[Segment] = []
    for tag, old_from, old_to, new_from, new_to in matcher.get_opcodes():
        if tag == "equal":
            pieces.append(Segment(Op.EQUAL, "".join(old_tokens[old_from:old_to])))
            continue
        pieces.extend(_whole(Op.DELETE, "".join(old_tokens[old_from:old_to])))
        pieces.extend(_whole(Op.INSERT, "".join(new_tokens[new_from:new_to])))
    return _readable(pieces)


def _readable(pieces: list[Segment]) -> tuple[Segment, ...]:
    """Merge neighbouring changes so a rewritten phrase reads as one change.

    Two changed words with only a space between them would otherwise come out
    as change, space, change. The space joins both sides instead, and within a
    run of changes everything deleted comes before everything inserted.
    """
    merged: list[Segment] = []
    deleted, inserted = "", ""

    def flush() -> None:
        nonlocal deleted, inserted
        merged.extend((*_whole(Op.DELETE, deleted), *_whole(Op.INSERT, inserted)))
        deleted, inserted = "", ""

    for index, piece in enumerate(pieces):
        if piece.op is Op.DELETE:
            deleted += piece.text
        elif piece.op is Op.INSERT:
            inserted += piece.text
        elif piece.text.isspace() and 0 < index < len(pieces) - 1:
            # Opcodes alternate, so an equal piece inside the list has a change
            # on both sides.
            deleted += piece.text
            inserted += piece.text
        else:
            flush()
            merged.append(piece)
    flush()
    return tuple(merged)


def _words(entries: list[BlockDiff], op: Op) -> int:
    return sum(
        count_words(segment.text)
        for entry in entries
        for segment in entry.segments
        if segment.op is op
    )


__all__ = [
    "SIMILARITY_MAX_PAIRS",
    "SIMILARITY_THRESHOLD",
    "WORD_DIFF_MAX_CHARS",
    "BlockDiff",
    "Change",
    "DocumentDiff",
    "Granularity",
    "Op",
    "Segment",
    "diff",
]
