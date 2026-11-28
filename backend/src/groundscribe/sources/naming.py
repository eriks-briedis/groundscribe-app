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


def _without_control(name: str) -> str:
    return "".join(char for char in name if unicodedata.category(char) not in _NOT_TEXT)


def file_name(raw: str) -> str:
    """A name as it arrived with a file: the last path part, made displayable.

    A long name keeps its extension, which is what decides how the file is read.
    """
    last = _without_control(raw).replace("\\", "/").rpartition("/")[2].strip()
    if len(last) > MAX_NAME_LENGTH:
        extension = PurePosixPath(last).suffix
        if len(extension) > _MAX_EXTENSION:
            extension = ""
        last = last[: MAX_NAME_LENGTH - len(extension)] + extension
    return last or UNTITLED


def title(raw: str) -> str:
    """A name the person typed: trimmed, and 1 to 200 characters long."""
    cleaned = _without_control(raw).strip()
    if not cleaned or len(cleaned) > MAX_NAME_LENGTH:
        raise InvalidInput(
            f"The name must be 1 to {MAX_NAME_LENGTH} characters long.", field="name"
        )
    return cleaned


__all__ = ["UNTITLED", "file_name", "title"]
