"""Why a document was refused."""

from __future__ import annotations


class InvalidDocument(Exception):
    """The JSON is not a document the editor could have produced.

    The message names the place and the rule, never the text at that place.
    """


__all__ = ["InvalidDocument"]
