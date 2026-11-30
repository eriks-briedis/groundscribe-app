"""Finding the passage a note quotes in the blocks of the article.

The editor is asked to copy the passage exactly, and a model that is shown Markdown copies
what it was shown: with the curly quotes made straight, a line break turned into a space, the
marks of emphasis left in. So a quote is looked for as it is first, and when it is not there,
as the same words with the whitespace read as one space, the quotation marks read as plain
ones and the Markdown marks ``*`` and `` ` `` left out on both sides. A passage is one that
lies within one block; the first place it is found is taken.
"""

from __future__ import annotations

from collections.abc import Sequence

from groundscribe.comments.models import RangeTarget
from groundscribe.document import Block
from groundscribe.document.utf16 import utf16_offset

#: The curly, low and reversed quotation marks, by code point, and the plain mark each one is
#: read as.
_QUOTE_MARKS = {
    **dict.fromkeys(map(ord, "\u2018\u2019\u201a\u201b"), "'"),
    **dict.fromkeys(map(ord, "\u201c\u201d\u201e\u201f"), '"'),
}

#: What Markdown writes around words, and the text of a block never shows.
_MARKS = "*`"


def locate(blocks: Sequence[Block], quote: str) -> RangeTarget | None:
    """Where ``quote`` is in the blocks, or ``None`` if no one block holds it."""
    words = quote.strip()
    if not words:
        return None
    for block in blocks:
        first = block.text.find(words)
        if first >= 0:
            return _target(block, first, first + len(words))
    folded, _ = _folded(words)
    folded = folded.strip()
    if not folded:
        return None
    for block in blocks:
        text, origin = _folded(block.text)
        first = text.find(folded)
        if first >= 0:
            return _target(block, origin[first], origin[first + len(folded) - 1] + 1)
    return None


def _target(block: Block, start: int, end: int) -> RangeTarget:
    """The target for the stretch ``start`` to ``end`` (string indexes) of the block's text."""
    return RangeTarget(
        kind="range",
        block_id=block.id,
        start=utf16_offset(block.text, start),
        end=utf16_offset(block.text, end),
        quote=block.text[start:end],
        code=block.type == "codeBlock",
    )


def _folded(text: str) -> tuple[str, list[int]]:
    """``text`` as it is compared, and for each of its characters the index in ``text`` it
    stands for: a run of whitespace is one space, standing for the run's first character."""
    characters: list[str] = []
    origin: list[int] = []
    for index, character in enumerate(text):
        if character in _MARKS:
            continue
        if character.isspace():
            if characters and characters[-1] == " ":
                continue
            characters.append(" ")
        else:
            characters.append(character.translate(_QUOTE_MARKS))
        origin.append(index)
    return "".join(characters), origin


__all__ = ["locate"]
