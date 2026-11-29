"""Checking what the model answered against the article it was asked about, and not believing it.

The model returns a replacement, a note and suggestions for other places. The
code decides what is kept: a replacement equal to the passage is no edit; a
suggestion is kept only if its quote is found exactly once in the article outside
every passage of the run, as plain text of one block, and changes something; and
every figure of the replacement that neither the passage, the instructions nor the
sources shown state is listed for the writer to look at. Nothing is repaired or
guessed.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from groundscribe.checking.numbers import missing_figures
from groundscribe.claims.hashing import normalise
from groundscribe.comments.limits import MAX_SUGGESTIONS_PER_GROUP
from groundscribe.comments.models import BlocksTarget, RangeTarget, Target
from groundscribe.document.markdown import is_inline, range_markdown
from groundscribe.document.text import block_text
from groundscribe.document.utf16 import utf16_length, utf16_offset
from groundscribe.editing.material import Article, Material
from groundscribe.editing.proposer import BlocksEdit, Elsewhere
from groundscribe.editing.scopes import Scope

#: The address of a Markdown link, which is not prose and whose digits are not figures.
_DESTINATION = re.compile(r"\]\([^)]*\)")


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
        return RangeTarget(
            kind="range",
            block_id=article.nodes[scope.first]["attrs"]["id"],
            start=scope.span[0],
            end=scope.span[1],
            quote=quote,
        )
    return BlocksTarget(
        kind="blocks",
        block_ids=[node["attrs"]["id"] for node in article.nodes[scope.first : scope.last + 1]],
        quote=quote,
    )


def verify(
    answer: BlocksEdit, material: Material, article: Article, scopes: Sequence[Scope]
) -> Verified:
    """What of ``answer`` can be kept, for a passage described by ``material``.

    ``scopes`` are the passages of every group of the run: a suggestion may
    not touch any of them.
    """
    replacement = _cleaned(answer.replacement)
    changed = normalise(replacement) != normalise(material.original)
    suggestions, dropped = _suggestions(answer.elsewhere, material, article, scopes)
    return Verified(
        replacement=replacement if changed else None,
        note=answer.note or None,
        unverified_figures=tuple(_unverified(replacement, [material.original, *material.supplied])),
        suggestions=suggestions,
        dropped=dropped,
    )


def _cleaned(markdown: str) -> str:
    """The Markdown with Windows line ends made plain and the blank lines around it removed."""
    return markdown.replace("\r\n", "\n").strip("\n")


def _unverified(replacement: str, references: Sequence[str]) -> list[str]:
    """The figures of the replacement that none of the references state."""
    return missing_figures(_prose(replacement), *(_prose(text) for text in references))


def _prose(markdown: str) -> str:
    return _DESTINATION.sub("]", markdown)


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
    replacement = _cleaned(item.replacement)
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
        ),
        original=original,
        replacement=replacement,
        reason=item.reason,
        unverified_figures=tuple(_unverified(replacement, [original, *material.supplied])),
    )


def _only_place(
    article: Article, quote: str, scopes: Sequence[Scope]
) -> tuple[int, int, int] | None:
    """The block and UTF-16 range of ``quote`` if it occurs exactly once outside every scope."""
    if not quote:
        return None
    found: list[tuple[int, int, int]] = []
    for number, node in enumerate(article.nodes):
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


__all__ = ["Suggestion", "Verified", "target_of", "verify"]
