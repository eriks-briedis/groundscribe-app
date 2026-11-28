"""Source enumerations, stored by value."""

from __future__ import annotations

from enum import StrEnum


class SourceRole(StrEnum):
    """What the writer brought the file for."""

    #: Evidence that claims are checked against.
    SOURCE = "source"
    #: An existing draft, to start writing from. Never used as evidence.
    DRAFT = "draft"


class RevisionStatus(StrEnum):
    """Where a revision stands in being read."""

    PROCESSING = "processing"
    READY = "ready"
    #: The file is kept but its text cannot be read; ``status_detail`` says why.
    UNREADABLE = "unreadable"
    #: Reading the file went wrong in a way the file does not explain.
    FAILED = "failed"


class LocatorKind(StrEnum):
    """How a passage of a revision is addressed."""

    LINE = "line"
    PAGE = "page"
    PARAGRAPH = "paragraph"
    ROW = "row"
    #: No text was read, so nothing can be addressed.
    NONE = "none"


class SegmentKind(StrEnum):
    """What a segment is, for showing it and for choosing what to quote."""

    HEADING = "heading"
    PARAGRAPH = "paragraph"
    LIST = "list"
    CODE = "code"
    QUOTE = "quote"
    ROW = "row"


__all__ = ["LocatorKind", "RevisionStatus", "SegmentKind", "SourceRole"]
