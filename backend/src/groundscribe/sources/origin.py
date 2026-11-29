"""Where a source, and a version of it, came from.

Whoever brings a source says where the original lives (a path in a repository,
an address, a record reference), which version it is and who wrote it. This is
kept and shown so that a writer can find the original again and a later import
can tell the same source from a new one. **None of it is ever used as a path or
fetched.** It is text a program sent, treated like a name: control characters
are removed and the length is bounded.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from groundscribe.accounts.errors import InvalidInput
from groundscribe.sources import naming
from groundscribe.sources.limits import MAX_ORIGIN_DETAIL_LENGTH, MAX_ORIGIN_LENGTH


@dataclass(frozen=True)
class Origin:
    """What was said about where a source and one of its revisions came from."""

    #: The original's place. The source's identity for a later import.
    location: str | None = None
    #: A commit, a record revision or a version label.
    revision: str | None = None
    author: str | None = None
    recorded_at: datetime | None = None


def clean_origin(
    *,
    location: str | None = None,
    revision: str | None = None,
    author: str | None = None,
    recorded_at: str | None = None,
) -> Origin:
    """The origin as it is kept, or ``InvalidInput`` naming the field that is not."""
    return Origin(
        location=naming.optional_text(location, limit=MAX_ORIGIN_LENGTH, field="origin"),
        revision=naming.optional_text(
            revision, limit=MAX_ORIGIN_DETAIL_LENGTH, field="origin_revision"
        ),
        author=naming.optional_text(author, limit=MAX_ORIGIN_DETAIL_LENGTH, field="origin_author"),
        recorded_at=_instant(recorded_at),
    )


def _instant(raw: str | None) -> datetime | None:
    """An ISO 8601 date or time. One without a zone is read as UTC, which is how times are kept."""
    text = naming.optional_text(raw, limit=64, field="origin_recorded_at")
    if text is None:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise InvalidInput(
            "The origin_recorded_at is not an ISO 8601 date or time, such as 2026-03-04T12:00:00Z.",
            field="origin_recorded_at",
        ) from None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


__all__ = ["Origin", "clean_origin"]
