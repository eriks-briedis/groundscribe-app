"""What the writer asked a draft to be, and asking for one.

A brief becomes the payload of a ``draft_article`` job, and is read back from
it to show what the last draft was made from.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.drafting.errors import NothingToDraftFrom, TooManyDrafts, UnknownSource
from groundscribe.drafting.limits import (
    MAX_DRAFTS_PER_MINUTE,
    OUTPUT_TOKENS_BY_LENGTH,
    WORDS_BY_LENGTH,
)
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.projects.locks import lock_article
from groundscribe.projects.models import Article
from groundscribe.reviewing.keys import review_key
from groundscribe.revising.errors import SomethingIsBeingWritten
from groundscribe.sources.passages import any_unknown, has_source_text

DRAFT_ARTICLE = "draft_article"


def draft_key(article_id: str) -> str:
    """What makes two requests the same work: one live draft per article."""
    return f"draft:{article_id}"


class DraftLength(StrEnum):
    SHORT = "short"
    MEDIUM = "medium"
    LONG = "long"

    @property
    def words(self) -> int:
        """The most words the article is asked to have."""
        return WORDS_BY_LENGTH[self.value][1]

    @property
    def min_words(self) -> int:
        """The fewest words the article is asked to have, when the material allows."""
        return WORDS_BY_LENGTH[self.value][0]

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


def enqueue_draft(
    session: Session, article: Article, brief: Brief, *, user_id: str, clock: Clock
) -> Job:
    """Queue a draft of the article, or hand back the one already waiting or running.

    Refused with :class:`UnknownSource` for a source that is not the project's,
    and with :class:`NothingToDraftFrom` when the brief says nothing and no
    source has text to draw on. A draft already live is returned as it is: it
    is not replaced, and does not count towards the limit. Refused with
    :class:`TooManyDrafts` after ``MAX_DRAFTS_PER_MINUTE`` requests in the last
    minute, and with :class:`~groundscribe.revising.errors.SomethingIsBeingWritten` while a
    review is waiting or running (unless a draft is: that one is handed back). Takes the
    article's row lock, so that a review asked for at the same moment sees the draft.
    """
    if brief.source_ids and any_unknown(session, article.project_id, brief.source_ids):
        raise UnknownSource()
    if brief.is_blank and not has_source_text(session, article.project_id, brief.source_ids):
        raise NothingToDraftFrom()
    lock_article(session, article)
    queue = JobQueue(session, clock=clock)
    live = queue.active(draft_key(article.id))
    if live is not None:
        return live
    if queue.active(review_key(article.id)) is not None:
        raise SomethingIsBeingWritten()
    wait = queue.wait_for_room(DRAFT_ARTICLE, article.id, limit=MAX_DRAFTS_PER_MINUTE)
    if wait is not None:
        raise TooManyDrafts(wait)
    return queue.enqueue(
        kind=DRAFT_ARTICLE,
        payload=brief.to_payload(),
        dedupe_key=draft_key(article.id),
        user_id=user_id,
        project_id=article.project_id,
        article_id=article.id,
    )


__all__ = ["DRAFT_ARTICLE", "Brief", "DraftLength", "draft_key", "enqueue_draft"]
