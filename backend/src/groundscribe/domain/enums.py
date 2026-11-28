"""Domain enumerations.

:class:`~enum.StrEnum`s stored by value, so the database holds the same stable
string the code uses. Renaming a member rewrites the meaning of rows already on
disk.
"""

from __future__ import annotations

from enum import StrEnum


class ArtifactType(StrEnum):
    """The kind of artefact a content-addressed :class:`ArtifactSnapshot` holds.

    The payloads of a model call are content-addressed for two reasons: the
    integrity check that detects tampering applies to them unchanged, and a
    repair attempt that resends a nearly identical request dedups against the
    original instead of storing it twice.

    Kept as distinct response kinds rather than one, so a response that parses
    but fails validation is stored beside its repaired successor instead of
    replacing it.
    """

    #: One revision of an article: the editor's document as canonical JSON.
    DOCUMENT = "document"
    EFFECTIVE_REQUEST = "effective_request"
    RAW_RESPONSE = "raw_response"
    PARSED_RESPONSE = "parsed_response"


__all__ = ["ArtifactType"]
