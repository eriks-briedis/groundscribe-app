"""What a review is asked to read the article with, and asking for one.

A request carries the writer's line for the editor, or none, and whether the writer starts over.
It becomes the payload of a ``review_article`` job, and the line is remembered for the article,
so that the next review starts from it. One review at a time per article, and none while a draft,
a revision or a run of edits is being written: each of them is about to change the article, and
a review reads it as it is saved.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.drafting.brief import draft_key
from groundscribe.editing.request import edit_key
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.projects.locks import lock_article
from groundscribe.projects.models import Article
from groundscribe.reviewing.errors import BriefTooLong, ReviewInProgress, TooManyReviews
from groundscribe.reviewing.keys import review_key
from groundscribe.reviewing.limits import MAX_BRIEF_CHARS, MAX_REVIEWS_PER_MINUTE
from groundscribe.revising.errors import SomethingIsBeingWritten
from groundscribe.revising.waiting import revision_key

REVIEW_ARTICLE = "review_article"


@dataclass(frozen=True)
class ReviewRequest:
    #: The writer's line for the editor; ``None`` when there is none.
    brief: str | None
    #: The writer started over: the editor is not told of the earlier rounds, and this review
    #: replaces them as round 1.
    fresh: bool = False

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> ReviewRequest:
        # A request queued before rounds were kept has no ``fresh``, and is not one.
        return cls(payload["brief"], bool(payload.get("fresh", False)))

    def payload(self) -> dict[str, Any]:
        return {"brief": self.brief, "fresh": self.fresh}


def clean_brief(brief: str) -> str | None:
    """The writer's line as it is kept: on one line, with the spaces around it and inside it
    trimmed to one; ``None`` when nothing is left of it.

    Raises :class:`~groundscribe.reviewing.errors.BriefTooLong`.
    """
    line = " ".join(brief.split())
    if len(line) > MAX_BRIEF_CHARS:
        raise BriefTooLong()
    return line or None


def enqueue_review(
    session: Session,
    article: Article,
    brief: str | None,
    *,
    user_id: str,
    fresh: bool = False,
    clock: Clock,
) -> Job:
    """Queue a review of the article, and keep ``brief`` as its line for the editor.

    A ``brief`` of ``None`` is the writer's saved line; a given one replaces it, and an empty
    one clears it. With ``fresh`` the editor is not told of the earlier rounds, and the review
    replaces them when it is recorded. Takes the article's row lock, so a second request made
    at the same moment waits and then sees what the first did. Refused with
    :class:`ReviewInProgress` while a review is waiting or running, with
    :class:`~groundscribe.revising.errors.SomethingIsBeingWritten` while a draft, a revision
    or a run of edits is, with :class:`~groundscribe.reviewing.errors.BriefTooLong`, and with
    :class:`TooManyReviews` after ``MAX_REVIEWS_PER_MINUTE`` requests in the last minute.
    """
    lock_article(session, article)
    queue = JobQueue(session, clock=clock)
    if queue.active(review_key(article.id)) is not None:
        raise ReviewInProgress()
    if any(
        queue.active(key) is not None
        for key in (revision_key(article.id), draft_key(article.id), edit_key(article.id))
    ):
        raise SomethingIsBeingWritten()
    line = article.review_brief if brief is None else clean_brief(brief)
    wait = queue.wait_for_room(REVIEW_ARTICLE, article.id, limit=MAX_REVIEWS_PER_MINUTE)
    if wait is not None:
        raise TooManyReviews(wait)
    article.review_brief = line
    return queue.enqueue(
        kind=REVIEW_ARTICLE,
        payload=ReviewRequest(line, fresh).payload(),
        dedupe_key=review_key(article.id),
        user_id=user_id,
        project_id=article.project_id,
        article_id=article.id,
    )


__all__ = ["REVIEW_ARTICLE", "ReviewRequest", "clean_brief", "enqueue_review", "review_key"]
