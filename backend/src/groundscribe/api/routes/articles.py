"""A project's articles: list, make, rename, copy, delete.

An article has the project's sources and nothing else in common with its neighbours: its own
revisions, claims, comments and reviews. Making one needs no model.
"""

from __future__ import annotations

from fastapi import APIRouter

from groundscribe.api.deps import CurrentUser, ReadSessionDep, RuntimeDep, SessionDep
from groundscribe.api.document_reconciler import document_reconciler
from groundscribe.api.project_access import (
    article_library,
    article_out,
    article_summaries,
    current_article_out,
    findings_out,
    owned_article,
    owned_project,
    revision_log,
)
from groundscribe.api.project_schemas import (
    ArticleList,
    ArticleOut,
    CreateArticleRequest,
    RenameArticleRequest,
)
from groundscribe.document import empty_document
from groundscribe.projects.content import prepare

router = APIRouter(prefix="/projects/{project_id}/articles", tags=["articles"])


@router.get("", operation_id="list_articles")
def list_articles(
    project_id: str, user: CurrentUser, session: ReadSessionDep, runtime: RuntimeDep
) -> ArticleList:
    """The project's articles, the one whose document was saved last first.

    Each has what a list shows: its length, its version, how many comments are open and how
    many of its claims are in each state. The list is made in a fixed number of queries.
    """
    project = owned_project(session, project_id, user)
    return ArticleList(articles=article_summaries(session, project))


@router.post("", operation_id="create_article", status_code=201)
def create_article(
    project_id: str,
    body: CreateArticleRequest,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> ArticleOut:
    """A new article in the project, with `document` or an empty page as its first revision.

    Without a `title` the article is titled by its first heading, and keeps following it.
    """
    project = owned_project(session, project_id, user)
    prepared = prepare(empty_document() if body.document is None else body.document)
    article = article_library(session, runtime).create(project, title=body.title, prepared=prepared)
    document_reconciler(session)(article, prepared.document, 1, article.created_at)
    head = revision_log(session, runtime).head(article)
    # Every claim of a new article is unchecked, so there is nothing to tally.
    return article_out(article, head, findings_out({}))


@router.patch("/{article_id}", operation_id="rename_article")
def rename_article(
    project_id: str,
    article_id: str,
    body: RenameArticleRequest,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> ArticleOut:
    """Give the article a title of its own; it no longer follows the document's."""
    article = owned_article(session, project_id, article_id, user)
    article_library(session, runtime).rename(article, body.title)
    head = revision_log(session, runtime).head(article)
    return current_article_out(session, article, head)


@router.delete("/{article_id}", operation_id="delete_article", status_code=204)
def delete_article(
    project_id: str, article_id: str, user: CurrentUser, session: SessionDep, runtime: RuntimeDep
) -> None:
    """Delete the article with its revisions, claims, comments and reviews. Its sources stay.

    Whatever it has waiting or running in the queue is stopped first.
    """
    article = owned_article(session, project_id, article_id, user)
    article_library(session, runtime).delete(article)


@router.post("/{article_id}/duplicate", operation_id="duplicate_article", status_code=201)
def duplicate_article(
    project_id: str, article_id: str, user: CurrentUser, session: SessionDep, runtime: RuntimeDep
) -> ArticleOut:
    """A new article whose first revision is this one's current text, titled `(copy)`.

    Its comments, claims, reviews and revisions are not copied, and the marks of the claims and
    comments are taken off its text. A table keeps the source it was copied from.
    """
    article = owned_article(session, project_id, article_id, user)
    copy = article_library(session, runtime).duplicate(article)
    head = revision_log(session, runtime).head(copy)
    return article_out(copy, head, findings_out({}))


__all__ = ["router"]
