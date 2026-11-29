"""Markdown for the text of an article: a whole block, or a range inside one.

A port of the web app's Markdown writer (``frontend/src/editor/markdown/``) for
what a model is shown and what an edit is stored as: one text block (a
paragraph, a heading or a code block), or part of the text of one. Annotation
marks and block ids are never written, and a block's place in a list or a
quotation is not: each text block stands alone.

The text is cut into pieces (characters, emphasis delimiters, code spans, line
breaks), then two passes make the result read back as the same text. Emphasis
only works where CommonMark's flanking rules hold, so a character next to a
delimiter that would break them is written as a numeric character reference;
and characters that would start Markdown syntax are backslash-escaped. Bold is
always ``**`` and italic always ``_``, so two delimiter runs of one kind never
touch.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field, replace
from enum import Enum, auto
from itertools import pairwise
from typing import Any

from groundscribe.document.text import block_text, inline_text
from groundscribe.document.utf16 import utf16_length, utf16_slice


@dataclass(frozen=True)
class _Format:
    href: str | None = None
    bold: bool = False
    italic: bool = False
    code: bool = False


@dataclass(frozen=True)
class _Run:
    """A stretch of text in one format, or a line break (``text`` is ``None``)."""

    text: str | None
    format: _Format = field(default_factory=_Format)


_BREAK = _Run(None)


@dataclass(frozen=True)
class _Tag:
    """Text written as it is, between the runs, outside the rules of Markdown.

    An opening tag goes inside the emphasis that opens after it, and a closing tag
    inside the emphasis that closes after it, so the tags nest with the text
    they mark.
    """

    text: str
    opening: bool


#: One layer of emphasis or link around text: ``("link", href)``, ``("bold",)`` or ``("italic",)``.
_Layer = tuple[str, ...]


@dataclass
class _Char:
    char: str
    #: Written as a character reference, which counts as punctuation to the parser.
    entity: bool = False


@dataclass(frozen=True)
class _Raw:
    text: str


@dataclass(frozen=True)
class _Delimiter:
    text: str
    opening: bool


class _LineBreak(Enum):
    BREAK = auto()


_Piece = _Char | _Raw | _Delimiter | _LineBreak


class _Class(Enum):
    SPACE = auto()
    PUNCTUATION = auto()
    WORD = auto()


def block_markdown(node: dict[str, Any]) -> str:
    """The Markdown of one text block: a paragraph, a ``#`` heading or a fenced code block."""
    return _block(node, {}, {})


def range_markdown(node: dict[str, Any], start: int, end: int) -> str:
    """The inline Markdown of the text of a block between two UTF-16 offsets.

    In a code block that is the text itself, which has no Markdown form. A space at
    either end of the range is written as it is: it is the range's own, and the web
    app keeps it where a paragraph's Markdown would trim it.
    """
    if node["type"] == "codeBlock":
        return utf16_slice(block_text(node), start, end)
    return _inline(_runs(node, start, end, {}, {}), heading=False, literal_edges=True)


def marked_markdown(node: dict[str, Any], start: int, end: int, opening: str, closing: str) -> str:
    """The Markdown of the block with ``opening`` and ``closing`` written, as they are, around the
    text between two UTF-16 offsets: how a passage is shown in its place."""
    return _block(node, {start: opening}, {end: closing})


def _block(node: dict[str, Any], opens: dict[int, str], closes: dict[int, str]) -> str:
    if node["type"] == "codeBlock":
        return _fenced(node, _tagged(block_text(node), opens | closes))
    heading = node["type"] == "heading"
    line = _inline(_runs(node, 0, None, opens, closes), heading=heading)
    if not heading:
        return line
    return f"{'#' * node['attrs']['level']}{' ' + line if line else ''}"


def _tagged(text: str, tags: dict[int, str]) -> str:
    """``text`` with each tag written at its UTF-16 offset."""
    written: list[str] = []
    last = 0
    for place in sorted(tags):
        written.extend((utf16_slice(text, last, place), tags[place]))
        last = place
    written.append(utf16_slice(text, last, utf16_length(text)))
    return "".join(written)


_LINE_STARTS_A_BLOCK = re.compile(
    r"^ {0,3}(?:#{1,6}(?:\s|$)|>|[-+*](?:\s|$)|\d{1,9}[.)](?:\s|$)|`{3,}|~{3,}"
    r"|(?:[-*_][ \t]*){3,}$|(?:=+|-+)[ \t]*$)",
    re.MULTILINE,
)
_BLANK_LINE = re.compile(r"\n[ \t]*\n")
#: A first line indented by four spaces or a tab is a code block, not a paragraph.
_INDENTED_CODE = re.compile(r"(?: {4}|\t)")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def is_inline(markdown: str) -> bool:
    """Whether the Markdown is the content of one paragraph, as the web app's parser reads it.

    No blank line, no indented first line, and no line that opens a heading
    (``#``, or an underline of ``=`` or ``-`` under a line of text), a quotation,
    a list, a rule or a code fence. A line break written as a backslash at the
    end of a line is allowed.
    """
    return (
        not _BLANK_LINE.search(markdown)
        and not _INDENTED_CODE.match(markdown)
        and not _LINE_STARTS_A_BLOCK.search(markdown)
    )


def split_blocks(markdown: str) -> list[str]:
    """The Markdown cut into blocks at its blank lines, apart from those inside a code fence.

    Blank lines around the Markdown are not blocks; an empty text has none.
    """
    blocks: list[list[str]] = [[]]
    fence: str | None = None
    for line in markdown.replace("\r\n", "\n").split("\n"):
        opening = _FENCE.match(line)
        if fence is None and opening:
            fence = opening.group(1)
        elif fence is not None and line.strip().startswith(fence[0] * len(fence)):
            fence = None
        if fence is None and not line.strip() and blocks[-1]:
            blocks.append([])
        elif line.strip() or fence is not None:
            blocks[-1].append(line)
    return ["\n".join(lines) for lines in blocks if lines]


# ---------------------------------------------------------------- runs


def _runs(
    node: dict[str, Any],
    start: int,
    end: int | None,
    opens: dict[int, str],
    closes: dict[int, str],
) -> list[_Run | _Tag]:
    """The inline content between two offsets as runs of equally formatted text, with a tag
    at each offset the dictionaries name."""
    runs: list[_Run | _Tag] = []
    offset = 0
    for child in node.get("content", ()):
        text = inline_text(child)
        length = utf16_length(text)
        inside = sorted(place for place in opens | closes if offset < place < offset + length)
        for low, high in pairwise([offset, *inside, offset + length]):
            _tag(runs, low, opens, closes)
            first, last = max(start, low), high if end is None else min(end, high)
            if first < last:
                _add(runs, utf16_slice(text, first - offset, last - offset), _format_of(child))
        offset += length
    _tag(runs, offset, opens, closes)
    return runs


def _tag(
    runs: list[_Run | _Tag], place: int, opens: dict[int, str], closes: dict[int, str]
) -> None:
    """Add the tags at ``place``: a closing one first, so passages that touch do not overlap."""
    if place in closes:
        runs.append(_Tag(closes[place], opening=False))
    if place in opens:
        runs.append(_Tag(opens[place], opening=True))


def _add(runs: list[_Run | _Tag], text: str, format_: _Format) -> None:
    """Add ``text``, a line end in it being a break, merging into the run before it."""
    for number, part in enumerate(text.split("\n")):
        if number > 0:
            runs.append(_BREAK)
        if not part:
            continue
        last = runs[-1] if runs else None
        if isinstance(last, _Run) and last.text is not None and last.format == format_:
            runs[-1] = replace(last, text=last.text + part)
        else:
            runs.append(_Run(part, format_))


def _format_of(node: dict[str, Any]) -> _Format:
    marks = {mark["type"]: mark for mark in node.get("marks", ())}
    link = marks.get("link")
    return _Format(
        href=None if link is None else str(link["attrs"]["href"]),
        bold="bold" in marks,
        italic="italic" in marks,
        code="code" in marks,
    )


# ---------------------------------------------------------------- pieces


def _inline(runs: list[_Run | _Tag], *, heading: bool, literal_edges: bool = False) -> str:
    """The lines of one paragraph or heading; every line but the last ends in a hard break.

    With ``literal_edges`` a space at the very start or end is written as it is, not as a
    character reference, for a reader that keeps them.
    """
    pieces = _pieces(_on_one_line(runs) if heading else _without_trailing_breaks(runs))
    _protect_whitespace(pieces, literal_edges)
    _satisfy_flanking(pieces)
    lines = _split_lines(pieces)
    return "\n".join(
        _render_line(line, heading) + ("\\" if number < len(lines) - 1 else "")
        for number, line in enumerate(lines)
    )


def _is_break(run: _Run | _Tag) -> bool:
    return isinstance(run, _Run) and run.text is None


def _without_trailing_breaks(runs: list[_Run | _Tag]) -> list[_Run | _Tag]:
    """A line break that ends the block shows nothing and has no Markdown form."""
    end = len(runs)
    while end > 0 and _is_break(runs[end - 1]):
        end -= 1
    return runs[:end]


def _on_one_line(runs: list[_Run | _Tag]) -> list[_Run | _Tag]:
    """A heading is one line: each line end in it is a space, and one at either end is dropped."""
    joined: list[_Run | _Tag] = []
    line_end = False
    for run in runs:
        if _is_break(run):
            line_end = bool(joined)
            continue
        if line_end:
            joined.append(_Run(" "))
        line_end = False
        joined.append(run)
    return joined


def _layers(format_: _Format) -> list[_Layer]:
    layers: list[_Layer] = []
    if format_.href is not None:
        layers.append(("link", format_.href))
    if format_.bold:
        layers.append(("bold",))
    if format_.italic:
        layers.append(("italic",))
    return layers


def _opening(layer: _Layer) -> _Piece:
    if layer[0] == "link":
        return _Raw("[")
    return _Delimiter("**" if layer[0] == "bold" else "_", opening=True)


def _closing(layer: _Layer) -> _Piece:
    if layer[0] == "link":
        return _Raw(f"]({_destination(layer[1])})")
    return _Delimiter("**" if layer[0] == "bold" else "_", opening=False)


def _destination(href: str) -> str:
    return re.sub(r"[\\()<>&]", lambda found: "\\" + found.group(0), href)


def _code_span(text: str) -> str:
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * (longest + 1)
    # The parser strips one space from each end when both are there, and a
    # backtick at an edge would join the fence.
    strippable = text.startswith(" ") and text.endswith(" ") and text.strip(" ") != ""
    padding = " " if strippable or text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{padding}{text}{padding}{fence}"


def _pieces(runs: list[_Run | _Tag]) -> list[_Piece]:
    pieces: list[_Piece] = []
    open_layers: list[_Layer] = []

    def reshape(wanted: list[_Layer]) -> None:
        nonlocal open_layers
        shared = 0
        while shared < min(len(open_layers), len(wanted)) and open_layers[shared] == wanted[shared]:
            shared += 1
        pieces.extend(_closing(layer) for layer in reversed(open_layers[shared:]))
        pieces.extend(_opening(layer) for layer in wanted[shared:])
        open_layers = wanted

    waiting: list[_Piece] = []

    def settle() -> None:
        pieces.extend(waiting)
        waiting.clear()

    for run in runs:
        if isinstance(run, _Tag):
            # A closing tag stays inside the emphasis that is open; an opening one waits
            # for the emphasis that opens next.
            (waiting if run.opening else pieces).append(_Raw(run.text))
            continue
        if run.text is None:
            settle()
            reshape([])
            pieces.append(_LineBreak.BREAK)
            continue
        reshape(_layers(run.format))
        settle()
        if run.format.code:
            pieces.append(_Raw(_code_span(run.text)))
        else:
            pieces.extend(_Char(character) for character in run.text)
    settle()
    reshape([])
    return pieces


def _protect_whitespace(pieces: list[_Piece], literal_edges: bool) -> None:
    """Whitespace the parser would trim or reinterpret is written as a character reference."""
    for index, piece in enumerate(pieces):
        if not isinstance(piece, _Char) or not piece.char.isspace():
            continue
        at_start = index == 0 or pieces[index - 1] is _LineBreak.BREAK
        at_end = index == len(pieces) - 1 or pieces[index + 1] is _LineBreak.BREAK
        kept = literal_edges and piece.char == " " and (index == 0 or index == len(pieces) - 1)
        if not kept and (piece.char != " " or at_start or at_end):
            piece.entity = True


def _class_of(character: str) -> _Class:
    if character.isspace():
        return _Class.SPACE
    return (
        _Class.PUNCTUATION
        if unicodedata.category(character)[0] in "PS"
        or character in "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~"
        else _Class.WORD
    )


def _edge_class(piece: _Piece | None) -> _Class:
    """How the parser sees the edge of a piece that touches a delimiter."""
    if piece is None or piece is _LineBreak.BREAK:
        return _Class.SPACE
    if isinstance(piece, _Char) and not piece.entity:
        return _class_of(piece.char)
    return _Class.PUNCTUATION


def _encode(piece: _Piece | None) -> bool:
    if isinstance(piece, _Char) and not piece.entity:
        piece.entity = True
        return True
    return False


def _satisfy_flanking(pieces: list[_Piece]) -> None:
    """Turn neighbouring characters into references until every delimiter can do its job.

    Each round only adds references, so it ends.
    """
    changed = True
    while changed:
        changed = False
        for index, piece in enumerate(pieces):
            if not isinstance(piece, _Delimiter):
                continue
            before = pieces[index - 1] if index > 0 else None
            after = pieces[index + 1] if index + 1 < len(pieces) else None
            inner, outer = (after, before) if piece.opening else (before, after)
            if _edge_class(inner) is _Class.SPACE:
                changed = _encode(inner) or changed
            # ``_`` never works against a word character; ``**`` only fails there
            # when its content edge is punctuation.
            outer_may_be_word = piece.text == "**" and _edge_class(inner) is _Class.WORD
            if not outer_may_be_word and _edge_class(outer) is _Class.WORD:
                changed = _encode(outer) or changed


# ---------------------------------------------------------------- lines

_ALWAYS_ESCAPED = frozenset("\\`*[]<")
_CHARACTER_REFERENCE = re.compile(
    r"^(?:#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});"
)
_STARTS_A_BLOCK = re.compile(r"^(?:#{1,6}(?: |$)|>|[-+](?: |$)|-[- ]*$|=+$|~~~)")
_STARTS_A_NUMBERED_ITEM = re.compile(r"^(\d{1,9})[.)](?: |$)")


def _split_lines(pieces: list[_Piece]) -> list[list[_Piece]]:
    lines: list[list[_Piece]] = [[]]
    for piece in pieces:
        if piece is _LineBreak.BREAK:
            lines.append([])
        else:
            lines[-1].append(piece)
    return lines


def _is_plain(piece: _Piece | None) -> bool:
    return isinstance(piece, _Char) and not piece.entity


def _plain_text_from(line: list[_Piece], start: int) -> tuple[str, bool]:
    """The literal characters from ``start`` to the next piece that is not one, and whether
    that was the end of the line."""
    text: list[str] = []
    index = start
    while index < len(line) and _is_plain(line[index]):
        piece = line[index]
        assert isinstance(piece, _Char)
        text.append(piece.char)
        index += 1
    return "".join(text), index == len(line)


def _block_marker_index(line: list[_Piece]) -> int | None:
    """The character at the start of a line that would turn the line into a block, if any."""
    text, reaches_end = _plain_text_from(line, 0)
    # Stands for "something that is not a space follows".
    probe = text if reaches_end else f"{text}\u0001"
    if _STARTS_A_BLOCK.match(probe):
        return 0
    numbered = _STARTS_A_NUMBERED_ITEM.match(probe)
    return len(numbered.group(1)) if numbered else None


def _reference(character: str) -> str:
    return f"&#x{ord(character):X};"


def _render_line(line: list[_Piece], heading: bool) -> str:
    marker = None if heading else _block_marker_index(line)
    return "".join(_render(line, index, marker, heading) for index in range(len(line)))


def _render(line: list[_Piece], index: int, marker: int | None, heading: bool) -> str:
    piece = line[index]
    if isinstance(piece, _Raw):
        return piece.text
    if isinstance(piece, _Delimiter):
        return piece.text
    assert isinstance(piece, _Char)
    if piece.entity:
        return _reference(piece.char)
    escaped = _must_escape(line, index, marker, heading)
    return f"\\{piece.char}" if escaped else piece.char


def _must_escape(line: list[_Piece], index: int, marker: int | None, heading: bool) -> bool:
    piece = line[index]
    assert isinstance(piece, _Char)
    character = piece.char
    previous = line[index - 1] if index > 0 else None
    following = line[index + 1] if index + 1 < len(line) else None
    return (
        index == marker
        or character in _ALWAYS_ESCAPED
        or (character == "_" and not _between_word_characters(previous, following))
        or (
            character == "&"
            and bool(_CHARACTER_REFERENCE.match(_plain_text_from(line, index + 1)[0]))
        )
        # ``![`` would start an image.
        or (character == "!" and isinstance(following, _Raw) and following.text.startswith("["))
        # After a link's end these would complete a link or a definition.
        or (character in "(:" and isinstance(previous, _Raw) and previous.text.endswith("]"))
        # A closing run of ``#`` is dropped from a heading.
        or (heading and character == "#" and index == len(line) - 1)
    )


def _between_word_characters(previous: _Piece | None, following: _Piece | None) -> bool:
    return (
        isinstance(previous, _Char)
        and not previous.entity
        and _class_of(previous.char) is _Class.WORD
        and isinstance(following, _Char)
        and not following.entity
        and _class_of(following.char) is _Class.WORD
    )


def _fenced(node: dict[str, Any], text: str) -> str:
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    language = (node.get("attrs") or {}).get("language")
    # An info string cannot hold a backtick, and only its first word is the language.
    info = language if isinstance(language, str) and re.fullmatch(r"[^\s`]+", language) else ""
    return "\n".join([fence + info, *([text] if text else []), fence])


__all__ = [
    "block_markdown",
    "is_inline",
    "marked_markdown",
    "range_markdown",
    "split_blocks",
]
