"""Storing a finished revision, without overwriting what the writer did meanwhile.

A run reads the notes at one moment and writes minutes later. The revision is therefore
recorded under the article's lock and only if what it rests on is still there: every note
it answers still waiting, with the same words, and the run still wanted. A revision that
answers notes the writer changed meanwhile would answer words that no longer stand, so it is
not recorded, whole: the writer takes a revision entirely or not at all.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from groundscribe.comments.enums import CommentScope, CommentStatus
from groundscribe.comments.ledger import CommentLedger
from groundscribe.comments.models import Comment
from groundscribe.document.text import count_words
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.projects.models import Article
from groundscribe.revising.errors import NOTES_CHANGED, RevisionStopped
from groundscribe.revising.material import Material
from groundscribe.revising.snapshot import Snapshot
from groundscribe.revising.verify import Revision


def record(
    session: Session,
    snapshot: Snapshot,
    *,
    job_id: str,
    revision: Revision,
    material: Material,
    now: datetime,
) -> dict[str, Any] | None:
    """Make the notes the revision answers ``proposed``, and give the job's result.

    The result is the revision as the writer will be shown it. ``None`` when there is nothing
    to record it for: the article is gone, or the run was stopped while the model wrote.
    Raises :class:`~groundscribe.revising.errors.RevisionStopped` when a note it answers was
    reworded, answered or deleted meanwhile.
    """
    article = session.get(Article, snapshot.article_id)
    if article is None:
        return None
    CommentLedger(session).lock(article)
    job = session.get(Job, job_id, populate_existing=True)
    if job is None or job.status is not JobStatus.RUNNING:
        return None
    found = (session.get(Comment, (article.id, view.id)) for view in snapshot.notes)
    unchanged = [
        note
        for note, view in zip(found, snapshot.notes, strict=True)
        if note is not None
        and note.scope is CommentScope.ARTICLE
        and note.status is CommentStatus.PENDING
        and note.body == view.body
    ]
    if len(unchanged) != len(snapshot.notes):
        raise RevisionStopped.because(NOTES_CHANGED)
    for note in unchanged:
        note.status = CommentStatus.PROPOSED
        note.error = None
        note.updated_at = now
    return {
        "comment_ids": [view.id for view in snapshot.notes],
        "markdown": revision.markdown,
        "words": count_words(revision.markdown),
        "note": revision.note,
        "unverified_figures": list(revision.unverified_figures),
        "revision_ordinal": snapshot.revision_ordinal,
        "sources_used": material.sources.sources_used,
        "sources_cut": material.sources.cut,
    }


__all__ = ["record"]
