"""Offsets as the editor counts them.

The editor runs on JavaScript strings, so every offset in an anchor or an
annotation counts UTF-16 code units. Python counts code points; a character
outside the Basic Multilingual Plane is one here and two there.
"""

from __future__ import annotations

_LAST_BMP = 0xFFFF


def utf16_length(text: str) -> int:
    """How long ``text`` is in UTF-16 code units."""
    return len(text) + sum(1 for character in text if ord(character) > _LAST_BMP)


def utf16_offset(text: str, index: int) -> int:
    """The UTF-16 offset of the Python string index ``index`` in ``text``."""
    if not 0 <= index <= len(text):
        raise ValueError(f"index {index} is outside the text")
    return utf16_length(text[:index])


def string_index(text: str, offset: int) -> int:
    """The Python string index of the UTF-16 offset ``offset`` in ``text``.

    Refuses an offset past the end, and one that falls between the two halves
    of a surrogate pair: no character starts there.
    """
    if offset < 0:
        raise ValueError(f"offset {offset} is outside the text")
    units = 0
    for index, character in enumerate(text):
        if units == offset:
            return index
        units += 2 if ord(character) > _LAST_BMP else 1
        if units > offset:
            raise ValueError(f"offset {offset} is inside a surrogate pair")
    if units == offset:
        return len(text)
    raise ValueError(f"offset {offset} is outside the text")


def utf16_slice(text: str, start: int, end: int) -> str:
    """``text`` between two UTF-16 offsets, as JavaScript's ``slice`` gives it."""
    return text[string_index(text, start) : string_index(text, end)]


__all__ = ["string_index", "utf16_length", "utf16_offset", "utf16_slice"]
