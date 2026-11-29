"""Figures in a sentence, compared as numbers.

A model that says a passage supports "9 of 10 tests passed" because it
states "6 of 10" has made the commonest mistake there is, and a digit is the
one thing code can check about it. Only digits count: number words are not
figures, and neither is a digit inside a word (``Q3``, ``v2``, ``H100``).
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

#: Digits, with ``.`` or ``,`` between groups, that do not continue a word.
_FIGURE = re.compile(r"(?<!\w)\d+(?:[.,]\d+)*%?")

#: ``1,200`` and ``12,345.6``: a comma that groups thousands.
_GROUPED = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?")


def figures(text: str) -> list[str]:
    """The figures of ``text`` as written, in order."""
    return _FIGURE.findall(text)


def value_of(figure: str) -> str:
    """What the figure is worth, so that ``6`` and ``6.0`` and ``1,200`` and ``1200`` agree."""
    digits = figure.removesuffix("%")
    digits = digits.replace(",", "") if _GROUPED.fullmatch(digits) else digits.replace(",", ".")
    try:
        return format(Decimal(digits).normalize(), "f")
    except InvalidOperation:
        # A version number or a date: it can only be equal to itself.
        return digits


def first_missing(claim: str, passage: str) -> str | None:
    """The first figure of ``claim``, as written, that ``passage`` does not state."""
    present = {value_of(figure) for figure in figures(passage)}
    return next((figure for figure in figures(claim) if value_of(figure) not in present), None)


def missing_figures(text: str, *sources: str) -> list[str]:
    """The figures of ``text``, as written, that none of ``sources`` states.

    Each is listed once in the order it first appears, however often it is written.
    """
    present = {value_of(figure) for source in sources for figure in figures(source)}
    missing: dict[str, str] = {}
    for figure in figures(text):
        value = value_of(figure)
        if value not in present:
            missing.setdefault(value, figure)
    return list(missing.values())


__all__ = ["figures", "first_missing", "missing_figures", "value_of"]
