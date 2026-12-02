"""What the project and article routes share: loading them for their owner, and their shapes.

Every route under ``/projects/{project_id}`` starts with :func:`owned_project`, so a project
that belongs to somebody else is not found, whatever is asked of it. Every route under
``/projects/{project_id}/articles/{article_id}`` starts with :func:`owned_article`, which also
refuses an article that is not in that project, so an article of another of the writer's
projects is not found either.
"""

from __future__ import annotations

from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from groundscribe.accounts.models import User
from groundscribe.accounts.ownership import load_owned
from groundscribe.api.claim_schemas import ClaimCounts
from groundscribe.api.project_schemas import (
    ArticleOut,
    ArticleSummary,
    Findings,
    ProjectOut,
    RevisionOut,
    SaveConflict,
)
from groundscribe.app.runtime import Runtime
from groundscribe.claims.enums import ClaimState
from groundscribe.claims.ledger import ClaimLedger
from groundscribe.claims.models import Claim
from groundscribe.comments.ledger import CommentLedger
from groundscribe.projects.access import article_in_project, articles_of
from groundscribe.projects.articles import ArticleLibrary
from groundscribe.projects.library import ProjectLibrary
from groundscribe.projects.models import Article, Project, Revision
from groundscribe.projects.revisions import RevisionLog
from groundscribe.projects.saving import Conflict

CONFLICT_DETAIL = (
    "This document was changed somewhere else since you opened it. Nothing was overwritten."
)

#: How a refused save is described in the contract.
CONFLICT_RESPONSE: dict[int | str, dict[str, object]] = {
    409: {"model": SaveConflict, "description": "The document changed since `base_etag`."}
}


def owned_project(session: Session, project_id: str, user: User) -> Project:
    return load_owned(session, Project, project_id, owner=user, what="project")


def owned_article(session: Session, project_id: str, article_id: str, user: User) -> Article:
    """The article of the user's project; either one that is not theirs is not found."""
    return article_in_project(session, owned_project(session, project_id, user), article_id)


def revision_log(session: Session, runtime: Runtime) -> RevisionLog:
    return RevisionLog(session, runtime.blobs)


def article_library(session: Session, runtime: Runtime) -> ArticleLibrary:
    return ArticleLibrary(session, revision_log(session, runtime), clock=runtime.clock)


def project_library(session: Session, runtime: Runtime) -> ProjectLibrary:
    return ProjectLibrary(session, revision_log(session, runtime), clock=runtime.clock)


def findings_out(counts: dict[ClaimState, int] | None) -> Findings:
    """The findings of an article from how many of its attached claims are in each state."""
    counts = counts or {}
    return Findings(
        contradicted=counts.get(ClaimState.CONTRADICTED, 0),
        unsupported=counts.get(ClaimState.UNSUPPORTED, 0),
        needs_rechecking=counts.get(ClaimState.NEEDS_RECHECKING, 0),
    )


def claim_summary_out(counts: dict[ClaimState, int] | None) -> ClaimCounts:
    """How many of an article's attached claims are in each state; every state is present."""
    held = counts or {}
    return ClaimCounts(**{state.value: held.get(state, 0) for state in ClaimState})


def project_out(project: Project, article_count: int, source_count: int) -> ProjectOut:
    return ProjectOut(
        id=project.id,
        title=project.title,
        created_at=project.created_at,
        updated_at=project.updated_at,
        article_count=article_count,
        source_count=source_count,
    )


def current_project_out(session: Session, runtime: Runtime, project: Project) -> ProjectOut:
    """The project as it stands now, with its articles and sources counted."""
    library = project_library(session, runtime)
    return project_out(project, library.article_count(project), library.source_count(project))


def article_out(article: Article, head: Revision, findings: Findings) -> ArticleOut:
    return ArticleOut(
        id=article.id,
        project_id=article.project_id,
        title=article.title,
        title_is_custom=article.title_is_custom,
        created_at=article.created_at,
        updated_at=article.updated_at,
        revision_ordinal=head.ordinal,
        word_count=head.word_count,
        findings=findings,
    )


def current_article_out(session: Session, article: Article, head: Revision) -> ArticleOut:
    """The article as it stands now, with its claims tallied."""
    counts = ClaimLedger(session).findings(Claim.article_id == article.id).get(article.id)
    return article_out(article, head, findings_out(counts))


def article_summaries(session: Session, project: Project) -> list[ArticleSummary]:
    """The project's articles, the one changed last first, for a list: in a fixed number of
    queries however many articles there are."""
    listed = articles_of(session, project)
    ids = [article.id for article, _head in listed]
    counts = ClaimLedger(session).findings(Claim.article_id.in_(ids))
    comments = CommentLedger(session).open_counts(ids)
    return [
        ArticleSummary(
            **article_out(article, head, findings_out(counts.get(article.id))).model_dump(),
            open_comment_count=comments.get(article.id, 0),
            claim_summary=claim_summary_out(counts.get(article.id)),
        )
        for article, head in listed
    ]


def revision_out(revision: Revision, article: Article) -> RevisionOut:
    return RevisionOut(
        ordinal=revision.ordinal,
        kind=revision.kind,
        name=revision.name,
        summary=revision.summary,
        word_count=revision.word_count,
        created_at=revision.created_at,
        updated_at=revision.updated_at,
        is_head=revision.id == article.head_revision_id,
    )


def conflict_response(conflict: Conflict, article: Article) -> JSONResponse:
    """409 with the current state, so the client can offer to reload or to keep its own."""
    body = SaveConflict(
        detail=CONFLICT_DETAIL,
        current_etag=conflict.current_etag,
        current_revision=revision_out(conflict.current_revision, article),
    )
    return JSONResponse(status_code=409, content=body.model_dump(mode="json"))


__all__ = [
    "CONFLICT_DETAIL",
    "CONFLICT_RESPONSE",
    "article_library",
    "article_out",
    "article_summaries",
    "claim_summary_out",
    "conflict_response",
    "current_article_out",
    "current_project_out",
    "findings_out",
    "owned_article",
    "owned_project",
    "project_library",
    "project_out",
    "revision_log",
    "revision_out",
]
