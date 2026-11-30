"""Finding the passage a note quotes in the blocks of the article.

The editor is asked to copy the passage as it reads, and a model that is shown Markdown copies
what it was shown: with the curly quotes made straight, a line break turned into a space, the
marks of emphasis, the escapes and the link syntax left in. So a quote is looked for as it is
first, and when it is not there, as the same words read as the article's text reads them: the
backslash escapes and character references of Markdown undone, a link read as its text, the
whitespace read as one space, the quotation marks read as plain ones and the marks ``*``,
`` ` `` and ``_`` of emphasis and code left out on both sides (an ``_`` between two letters is a
letter of the word, and stays). A quote that still is not there is tried once more without the
mark of a heading, a list item or a quotation at the start of its lines. A passage is one that
lies within one block; the first place it is found is taken.
"""

from __future__ import annotations

import re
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

#: What Markdown writes around words, and the text of a block never shows. An ``_`` is one of
#: these too, unless it stands between two letters or digits.
_MARKS = "*`"

#: ``[text](destination)``, as the exporter writes a link: the destination has its own
#: backslash escapes and no spaces.
_LINK = re.compile(r"\[((?:[^\[\]\\]|\\.)*)\]\(((?:[^()\\\s]|\\.)*)\)")

#: A backslash before punctuation or a line end (a hard break), or a numeric character
#: reference: what Markdown writes so that text is not taken for syntax, and how it writes a
#: space it must keep.
_ESCAPE = re.compile(r"\\([!-/:-@\[-`{-~])|\\(\n)|&#(?:[xX]([0-9a-fA-F]{1,6})|([0-9]{1,7}));")

#: The mark of a heading, a list item or a quotation, at the start of a line.
_LINE_MARK = re.compile(
    r"^[ \t]*(?:#{1,6}[ \t]+|[-*+][ \t]+|\d{1,9}[.)][ \t]+|>[ \t]?)", re.MULTILINE
)

_LAST_CODE_POINT = 0x10FFFF


def locate(blocks: Sequence[Block], quote: str) -> RangeTarget | None:
    """Where ``quote`` is in the blocks, or ``None`` if no one block holds it."""
    words = quote.strip()
    if not words:
        return None
    for block in blocks:
        first = block.text.find(words)
        if first >= 0:
            return _target(block, first, first + len(words))
    folded_blocks: list[tuple[Block, str, list[int]]] = []
    for block in blocks:
        text, origin = _folded(block.text)
        folded_blocks.append((block, text, origin))
    for strip_marks in (False, True):
        wanted = _folded(_plain(words, strip_marks=strip_marks))[0].strip()
        if not wanted:
            return None
        for block, text, origin in folded_blocks:
            first = text.find(wanted)
            if first >= 0:
                return _target(block, origin[first], origin[first + len(wanted) - 1] + 1)
    return None


def passage_key(text: str, *, from_markdown: bool) -> str:
    """``text`` as passages are compared, so that two quotes of the same words are the same.

    A quote the model wrote is read as Markdown first (``from_markdown``); a passage the article
    had is its own text, which has none to undo. Both then have their whitespace, quotation
    marks and emphasis marks read alike, as in :func:`locate`.
    """
    words = _plain(text.strip(), strip_marks=True) if from_markdown else text
    return _folded(words)[0].strip()


def _plain(quote: str, *, strip_marks: bool) -> str:
    """``quote`` as the text of the article would show it: the Markdown that is not part of the
    words taken out. The text of a block has none of it, so this is done to the quote only."""
    marked = _LINE_MARK.sub("", quote) if strip_marks else quote
    linked = _LINK.sub(lambda found: found.group(1), marked)
    return _ESCAPE.sub(_unescaped, linked)


def _unescaped(found: re.Match[str]) -> str:
    punctuation, line_end, hexadecimal, decimal = found.groups()
    if punctuation is not None:
        return punctuation
    if line_end is not None:
        return line_end
    number = int(hexadecimal, 16) if hexadecimal is not None else int(decimal)
    return chr(number) if 0 < number <= _LAST_CODE_POINT else found.group(0)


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
        if character in _MARKS or (character == "_" and not _in_word(text, index)):
            continue
        if character.isspace():
            if characters and characters[-1] == " ":
                continue
            characters.append(" ")
        else:
            characters.append(character.translate(_QUOTE_MARKS))
        origin.append(index)
    return "".join(characters), origin


def _in_word(text: str, index: int) -> bool:
    """Whether the character at ``index`` stands between two letters or digits."""
    return 0 < index < len(text) - 1 and text[index - 1].isalnum() and text[index + 1].isalnum()


__all__ = ["locate", "passage_key"]
