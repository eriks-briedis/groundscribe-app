"""What a source is called: names as a person sees them.

A name is for display only. It never builds a path: stored bytes are addressed
by their hash.
"""

from __future__ import annotations

import unicodedata
from pathlib import PurePosixPath

from groundscribe.accounts.errors import InvalidInput
from groundscribe.sources.limits import MAX_NAME_LENGTH

UNTITLED = "untitled"

#: Characters that are not text: control codes, and the line and paragraph separators.
_NOT_TEXT = frozenset({"Cc", "Zl", "Zp"})

#: The longest extension that is kept when a long name is cut.
_MAX_EXTENSION = 16


def without_control(name: str) -> str:
    """``name`` without control codes and line separators."""
    return "".join(char for char in name if unicodedata.category(char) not in _NOT_TEXT)


def file_name(raw: str) -> str:
    """A name as it arrived with a file: the last path part, made displayable.

    A long name keeps its extension, which is what decides how the file is read.
    """
    last = without_control(raw).replace("\\", "/").rpartition("/")[2].strip()
    if len(last) > MAX_NAME_LENGTH:
        extension = PurePosixPath(last).suffix
        if len(extension) > _MAX_EXTENSION:
            extension = ""
        last = last[: MAX_NAME_LENGTH - len(extension)] + extension
    return last or UNTITLED


def title(raw: str) -> str:
    """A name the person typed: trimmed, and 1 to 200 characters long."""
    cleaned = without_control(raw).strip()
    if not cleaned or len(cleaned) > MAX_NAME_LENGTH:
        raise InvalidInput(
            f"The name must be 1 to {MAX_NAME_LENGTH} characters long.", field="name"
        )
    return cleaned


def optional_text(raw: str | None, *, limit: int, field: str) -> str | None:
    """Free text that may be left out: trimmed, without control characters, or ``None``.

    For what a person or a program says about a source rather than what it is
    called, so an empty value is no value and not a refusal. Never a path.
    """
    if raw is None:
        return None
    cleaned = without_control(raw).strip()
    if len(cleaned) > limit:
        raise InvalidInput(f"The {field} can be up to {limit:,} characters long.", field=field)
    return cleaned or None


__all__ = ["UNTITLED", "file_name", "optional_text", "title", "without_control"]
