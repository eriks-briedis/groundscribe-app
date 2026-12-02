"""An article's current document: open it, save it.

Saving never calls a model and never waits on one. The document is checked
before the database is touched, so the transaction a save holds is short.
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from groundscribe.api.deps import CurrentUser, ReadSessionDep, RuntimeDep, SessionDep
from groundscribe.api.document_reconciler import document_reconciler
from groundscribe.api.project_access import (
    CONFLICT_RESPONSE,
    conflict_response,
    current_article_out,
    owned_article,
    revision_log,
    revision_out,
)
from groundscribe.api.project_schemas import OpenedDocument, SavedDocument, SaveDocumentRequest
from groundscribe.projects.content import prepare
from groundscribe.projects.saving import Conflict, DocumentSaver

router = APIRouter(
    prefix="/projects/{project_id}/articles/{article_id}/document", tags=["document"]
)


@router.get("", operation_id="open_document")
def open_document(
    project_id: str,
    article_id: str,
    user: CurrentUser,
    session: ReadSessionDep,
    runtime: RuntimeDep,
) -> OpenedDocument:
    """The article's current document, and the etag the next save must name."""
    article = owned_article(session, project_id, article_id, user)
    log = revision_log(session, runtime)
    head = log.head(article)
    return OpenedDocument(
        article=current_article_out(session, article, head),
        document=log.document(head),
        etag=article.document_etag,
        revision=revision_out(head, article),
    )


@router.put(
    "", operation_id="save_document", response_model=SavedDocument, responses=CONFLICT_RESPONSE
)
def save_document(
    project_id: str,
    article_id: str,
    body: SaveDocumentRequest,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> SavedDocument | JSONResponse:
    """Save the document. Refused with 409 if it changed since ``base_etag``.

    An autosave may update the latest revision in place; ``checkpoint`` always
    leaves a revision of its own.
    """
    prepared = prepare(body.document)
    article = owned_article(session, project_id, article_id, user)
    saver = DocumentSaver(
        session,
        revision_log(session, runtime),
        clock=runtime.clock,
        reconcile=document_reconciler(session),
    )
    outcome = saver.save(
        article, prepared, base_etag=body.base_etag, checkpoint=body.checkpoint, force=body.force
    )
    if isinstance(outcome, Conflict):
        return conflict_response(outcome, article)
    return SavedDocument(
        etag=outcome.etag,
        revision=revision_out(outcome.revision, article),
        saved_at=outcome.revision.updated_at,
        article=current_article_out(session, article, outcome.revision),
    )


__all__ = ["router"]
