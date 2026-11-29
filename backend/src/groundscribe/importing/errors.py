"""Why an import request was refused.

The refusals reuse the accounts errors' shape: a sentence for whoever asked.
"""

from __future__ import annotations

from groundscribe.accounts.errors import Conflict, NotFound
from groundscribe.importing.limits import MAX_STAGED_BYTES
from groundscribe.sources.formats import READABLE_EXTENSIONS

#: Said when a file the app has no reader for is sent.
UNREADABLE_FORMAT = (
    "Only files that can be read as text can be imported: " + ", ".join(READABLE_EXTENSIONS) + "."
)


class PreviewGone(NotFound):
    """The preview is not the caller's, never existed, or has expired.

    One error for all three, so that an identifier reveals nothing.
    """

    def __init__(self) -> None:
        super().__init__(
            "That preview has expired or does not exist. Call preview_source_import again."
        )


class StagingFull(Conflict):
    """The user already has as much staged as one user may."""

    def __init__(self) -> None:
        super().__init__(
            "You already have as much staged as one user may "
            f"({MAX_STAGED_BYTES // 1024 // 1024} MB). Commit your earlier previews, or wait "
            "for them and for your uploads to expire, then try again."
        )


__all__ = ["UNREADABLE_FORMAT", "PreviewGone", "StagingFull"]
