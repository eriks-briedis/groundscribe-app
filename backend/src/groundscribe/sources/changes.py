"""What changed between two revisions of a source, by the hash of each segment."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher


@dataclass(frozen=True)
class Changes:
    """``added`` are positions in the newer revision; ``removed`` counts the older one's."""

    added: list[int]
    removed: int


def compare(previous: Sequence[str], current: Sequence[str]) -> Changes:
    """The segments of ``current`` that ``previous`` has no match for, and the reverse count."""
    matching = SequenceMatcher(None, previous, current, autojunk=False).get_matching_blocks()
    kept = {position for block in matching for position in range(block.b, block.b + block.size)}
    return Changes(
        added=[position for position in range(len(current)) if position not in kept],
        removed=len(previous) - len(kept),
    )


__all__ = ["Changes", "compare"]
