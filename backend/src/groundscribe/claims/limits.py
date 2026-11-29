"""Limits on claims, kept apart so errors and rules name the same numbers."""

from __future__ import annotations

#: Linked passages one claim can hold.
MAX_EVIDENCE_PER_CLAIM = 10

#: The longest note for a hand link or a resolution.
MAX_NOTE_LENGTH = 1000

#: The longest note describing what a whole file shows.
MAX_FILE_NOTE_LENGTH = 500

__all__ = ["MAX_EVIDENCE_PER_CLAIM", "MAX_FILE_NOTE_LENGTH", "MAX_NOTE_LENGTH"]
