"""Checking what the model answered against the article it was asked about, and not believing it.

The model returns a replacement, a note and suggestions for other places. The
code decides what is kept: a replacement equal to the passage is no edit (for
text that is one block, or code, the same words; for blocks, the same blocks
with the same words); a suggestion is kept only if its quote is found exactly
once in the article outside every passage of the run, as plain text of one
block that is neither code nor a table cell, and changes something; and every figure of the
replacement that neither the passage, the instructions nor the sources shown
state is listed for the writer to look at, read as the writer will read it:
character references decoded and emphasis marks left out. Nothing is repaired
or guessed, but for the two things the code owns: the spaces at either end of a
range stay as they were, and the tags the prompt defused are put back.
"""

from __future__ import annotations

import html
import re
from collections.abc import Sequence
from dataclasses import dataclass

from groundscribe.checking.numbers import missing_figures
from groundscribe.claims.hashing import normalise
from groundscribe.comments.limits import MAX_SUGGESTIONS_PER_GROUP
from groundscribe.comments.models import BlocksTarget, RangeTarget, Target
from groundscribe.document.markdown import is_inline, range_markdown, split_blocks
from groundscribe.document.schema import TABLE_CELLS
from groundscribe.document.text import block_text
from groundscribe.document.utf16 import utf16_length, utf16_offset
from groundscribe.editing.material import PROMPT_TAGS, Article, Material
from groundscribe.editing.proposer import BlocksEdit, Elsewhere
from groundscribe.editing.scopes import Scope
from groundscribe.prompts.delimiters import restore

#: What Markdown writes that is not what the writer reads, in the order it can be told apart
#: from left to right: an escaped character is itself and starts nothing; the address of a link
#: is not prose and its digits are not figures; a character reference is the character it names;
#: and emphasis marks vanish, so that ``1**0**0`` reads as 100.
_MARKUP = re.compile(
    r"\\(?P<escaped>[!-/:-@\[-`{-~])"
    r"|\]\((?:\\.|[^)\\])*\)"
    r"|&(?:#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});"
    r"|\*+|(?<![A-Za-z0-9])_+|_+(?![A-Za-z0-9])"
)


@dataclass(frozen=True)
class Suggestion:
    """A change in the article outside the passage, with where it goes."""

    target: RangeTarget
    original: str
    replacement: str
    #: Why the model suggests it.
    reason: str
    unverified_figures: tuple[str, ...]


@dataclass(frozen=True)
class Verified:
    #: The replacement for the passage; ``None`` when it would change nothing.
    replacement: str | None
    note: str | None
    unverified_figures: tuple[str, ...]
    suggestions: tuple[Suggestion, ...]
    #: Suggestions the model made that were not kept.
    dropped: int


def target_of(article: Article, scope: Scope, quote: str) -> Target:
    """Where a proposal for the scope applies, as the web app anchors it."""
    if scope.span is not None:
        node = article.nodes[scope.first]
        return RangeTarget(
            kind="range",
            block_id=node["attrs"]["id"],
            start=scope.span[0],
            end=scope.span[1],
            quote=quote,
            code=node["type"] == "codeBlock",
        )
    return BlocksTarget(
        kind="blocks",
        block_ids=[node["attrs"]["id"] for node in article.nodes[scope.first : scope.last + 1]],
        quote=quote,
        in_place=article.runs[scope.first] != article.runs[scope.last],
    )


def verify(
    answer: BlocksEdit, material: Material, article: Article, scopes: Sequence[Scope]
) -> Verified:
    """What of ``answer`` can be kept, for a passage described by ``material``.

    ``scopes`` are the passages of every group of the run: a suggestion may
    not touch any of them.
    """
    replacement = _replacement(answer.replacement, material)
    suggestions, dropped = _suggestions(answer.elsewhere, material, article, scopes)
    return Verified(
        replacement=replacement if _changes(replacement, material) else None,
        note=answer.note or None,
        unverified_figures=tuple(
            unstated_figures(replacement, [material.original, *material.supplied])
        ),
        suggestions=suggestions,
        dropped=dropped,
    )


def _replacement(markdown: str, material: Material) -> str:
    """The model's replacement as it is stored.

    Code is the text exactly. Otherwise the blank lines around it are removed, and for
    a range the spaces at either end are the passage's own.
    """
    text = restore(markdown, *PROMPT_TAGS).replace("\r\n", "\n")
    if material.kind == "code":
        return text
    text = text.strip("\n")
    if material.kind != "range":
        return text
    core = text.strip()
    return f"{material.lead}{core}{material.trail}" if core else ""


def _changes(replacement: str, material: Material) -> bool:
    """Whether the replacement says something other than the passage.

    Code is compared exactly, as its spaces are its meaning. A range is compared by its words.
    Blocks are compared block by block, so that splitting a paragraph in two or joining two
    is a change.
    """
    if material.kind == "code":
        return replacement != material.original
    if material.kind == "range":
        return normalise(_without_edges(replacement, material)) != normalise(material.passage)
    return _block_words(replacement) != _block_words(material.original)


def _without_edges(replacement: str, material: Material) -> str:
    return replacement.removeprefix(material.lead).removesuffix(material.trail)


def _block_words(markdown: str) -> list[str]:
    return [normalise(block) for block in split_blocks(markdown)]


def unstated_figures(markdown: str, references: Sequence[str]) -> list[str]:
    """The figures of the Markdown, as the writer reads it, that none of the references state."""
    return missing_figures(_prose(markdown), *(_prose(text) for text in references))


def _prose(markdown: str) -> str:
    """The text as the writer reads it, which is what has figures in it."""
    return _MARKUP.sub(_read, markdown)


def _read(found: re.Match[str]) -> str:
    escaped = found.group("escaped")
    if escaped is not None:
        return escaped
    markup = found.group()
    if markup.startswith("]("):
        return "]"
    return html.unescape(markup) if markup.startswith("&") else ""


def _suggestions(
    items: Sequence[Elsewhere], material: Material, article: Article, scopes: Sequence[Scope]
) -> tuple[tuple[Suggestion, ...], int]:
    kept: list[Suggestion] = []
    places: list[tuple[int, int, int]] = []
    for item in items:
        if len(kept) >= MAX_SUGGESTIONS_PER_GROUP:
            break
        place = _only_place(article, item.quote.strip(), scopes)
        if place is None:
            continue
        suggestion = _suggestion(item, place, material, article)
        if suggestion is None or _overlaps(places, place):
            continue
        kept.append(suggestion)
        places.append(place)
    return tuple(kept), len(items) - len(kept)


def _suggestion(
    item: Elsewhere, place: tuple[int, int, int], material: Material, article: Article
) -> Suggestion | None:
    """The suggestion for the quote found at ``place``, or ``None`` if it is not one."""
    number, start, end = place
    node = article.nodes[number]
    if node["type"] == "codeBlock":
        # A suggestion is inline Markdown, and code has none: a quote found in code is left alone.
        return None
    replacement = restore(item.replacement, *PROMPT_TAGS).replace("\r\n", "\n").strip("\n")
    original = range_markdown(node, start, end)
    if not is_inline(replacement) or normalise(replacement) == normalise(original):
        return None
    return Suggestion(
        target=RangeTarget(
            kind="range",
            block_id=node["attrs"]["id"],
            start=start,
            end=end,
            quote=item.quote.strip(),
            code=False,
        ),
        original=original,
        replacement=replacement,
        reason=item.reason,
        unverified_figures=tuple(unstated_figures(replacement, [original, *material.supplied])),
    )


def _only_place(
    article: Article, quote: str, scopes: Sequence[Scope]
) -> tuple[int, int, int] | None:
    """The block and UTF-16 range of ``quote`` if it occurs exactly once outside every scope."""
    if not quote:
        return None
    found: list[tuple[int, int, int]] = []
    for number, node in enumerate(article.nodes):
        if node["type"] in TABLE_CELLS:
            continue
        text = block_text(node)
        index = text.find(quote)
        while index >= 0:
            start = utf16_offset(text, index)
            end = start + utf16_length(quote)
            if not _inside_a_scope(scopes, number, start, end):
                found.append((number, start, end))
            index = text.find(quote, index + 1)
    return found[0] if len(found) == 1 else None


def _inside_a_scope(scopes: Sequence[Scope], number: int, start: int, end: int) -> bool:
    return any(
        scope.first <= number <= scope.last
        and (scope.span is None or (scope.span[0] < end and start < scope.span[1]))
        for scope in scopes
    )


def _overlaps(places: Sequence[tuple[int, int, int]], place: tuple[int, int, int]) -> bool:
    number, start, end = place
    return any(other == number and first < end and start < last for other, first, last in places)


__all__ = ["Suggestion", "Verified", "target_of", "unstated_figures", "verify"]
