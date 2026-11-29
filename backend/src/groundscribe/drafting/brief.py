"""What the writer asked a draft to be, and asking for one.

A brief becomes the payload of a ``draft_article`` job, and is read back from
it to show what the last draft was made from.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.drafting.errors import NothingToDraftFrom, TooManyDrafts, UnknownSource
from groundscribe.drafting.limits import (
    MAX_DRAFTS_PER_MINUTE,
    OUTPUT_TOKENS_BY_LENGTH,
    WORDS_BY_LENGTH,
)
from groundscribe.drafting.sources import any_unknown, has_source_text
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.projects.models import Project

DRAFT_ARTICLE = "draft_article"

_WINDOW = timedelta(minutes=1)


def draft_key(project_id: str) -> str:
    """What makes two requests the same work: one live draft per project."""
    return f"draft:{project_id}"


class DraftLength(StrEnum):
    SHORT = "short"
    MEDIUM = "medium"
    LONG = "long"

    @property
    def words(self) -> int:
        """About how many words the article is asked to have."""
        return WORDS_BY_LENGTH[self.value]

    @property
    def output_tokens(self) -> int:
        """The output budget of the model call."""
        return OUTPUT_TOKENS_BY_LENGTH[self.value]


@dataclass(frozen=True)
class Brief:
    """What the writer gave: all optional, as entered but for stripping."""

    pointers: str | None = None
    notes: str | None = None
    reader: str | None = None
    length: DraftLength = DraftLength.MEDIUM
    voice: str | None = None
    #: ``None`` is every source that is ready; an empty tuple is none.
    source_ids: tuple[str, ...] | None = None

    @property
    def is_blank(self) -> bool:
        """Nothing was said about the article: only sources can give it a subject."""
        return self.pointers is None and self.notes is None

    @property
    def ranking_text(self) -> str:
        """The words that say which passages of the sources matter."""
        return " ".join(part for part in (self.pointers, self.notes, self.reader) if part)

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> Brief:
        source_ids = payload["source_ids"]
        return cls(
            pointers=payload["pointers"],
            notes=payload["notes"],
            reader=payload["reader"],
            length=DraftLength(payload["length"]),
            voice=payload["voice"],
            source_ids=None if source_ids is None else tuple(source_ids),
        )

    def to_payload(self) -> dict[str, Any]:
        return {
            "pointers": self.pointers,
            "notes": self.notes,
            "reader": self.reader,
            "length": self.length.value,
            "voice": self.voice,
            "source_ids": None if self.source_ids is None else list(self.source_ids),
        }


def enqueue_draft(session: Session, project: Project, brief: Brief, *, clock: Clock) -> Job:
    """Queue a draft of the project, or hand back the one already waiting or running.

    Refused with :class:`UnknownSource` for a source that is not the project's,
    and with :class:`NothingToDraftFrom` when the brief says nothing and no
    source has text to draw on. A draft already live is returned as it is: it
    is not replaced, and does not count towards the limit. Refused with
    :class:`TooManyDrafts` after ``MAX_DRAFTS_PER_MINUTE`` requests in the last
    minute.
    """
    if brief.source_ids and any_unknown(session, project.id, brief.source_ids):
        raise UnknownSource()
    if brief.is_blank and not has_source_text(session, project.id, brief.source_ids):
        raise NothingToDraftFrom()
    queue = JobQueue(session, clock=clock)
    live = queue.active(draft_key(project.id))
    if live is not None:
        return live
    now = clock()
    recent = list(
        session.scalars(
            select(Job.created_at)
            .where(
                Job.kind == DRAFT_ARTICLE,
                Job.project_id == project.id,
                Job.created_at > now - _WINDOW,
            )
            .order_by(Job.created_at)
        )
    )
    if len(recent) >= MAX_DRAFTS_PER_MINUTE:
        raise TooManyDrafts(recent[0] + _WINDOW - now)
    return queue.enqueue(
        kind=DRAFT_ARTICLE,
        payload=brief.to_payload(),
        dedupe_key=draft_key(project.id),
        user_id=project.user_id,
        project_id=project.id,
    )


__all__ = ["DRAFT_ARTICLE", "Brief", "DraftLength", "draft_key", "enqueue_draft"]
