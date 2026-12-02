"""An article's comments on selected text, the edits proposed for them, and the writer's decisions.

A comment is a mark in the document plus a row here, made by the web app with
the id it put in the mark. A model writes edits in a background job; nothing
here, and nothing in the job, changes the article: the web app applies an edit
the writer accepts, and the ordinary save stores it. The routes that change a
comment take the article's lock first, as a save does, so a change cannot
interleave with the save that reconciles the comments with the document.
"""

from __future__ import annotations

from fastapi import APIRouter, Response

from groundscribe.api.comment_access import comment_list, comment_out
from groundscribe.api.comment_schemas import (
    CommentList,
    CommentOut,
    FixCommentsRequest,
    FixStarted,
    ProposalDecisions,
    PutCommentRequest,
)
from groundscribe.api.deps import CurrentUser, ReadSessionDep, RuntimeDep, SessionDep
from groundscribe.api.project_access import owned_article
from groundscribe.comments.decisions import decide
from groundscribe.comments.ledger import CommentLedger
from groundscribe.comments.proposals import ProposalLedger
from groundscribe.connections.store import ConnectionStore
from groundscribe.editing.request import choose_comments, edit_key, enqueue_edits
from groundscribe.jobs.queue import JobQueue

router = APIRouter(prefix="/projects/{project_id}/articles/{article_id}", tags=["comments"])


@router.get("/comments", operation_id="list_comments")
def list_comments(
    project_id: str, article_id: str, user: CurrentUser, session: ReadSessionDep
) -> CommentList:
    """The comments whose mark is in the current document and the notes on the whole article,
    the edits proposed for them and the state of the run.

    A comment whose mark has left the document is not listed, and neither is an
    edit for one. An edit the writer rejected is history and is not listed.
    """
    return comment_list(session, owned_article(session, project_id, article_id, user))


@router.post("/comments/fix", operation_id="fix_comments", status_code=202)
def fix_comments(
    project_id: str,
    article_id: str,
    body: FixCommentsRequest,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> FixStarted:
    """Ask the saved model for edits for the comments that are waiting, or for those named.

    Answers 202 with the job to follow. A note on the whole article is never taken: without
    `comment_ids` it is left out, and named it is refused (`comment_ids`), because the
    revision of the article answers it. Refused with 422 when a named comment
    is not in the article or is not waiting for an edit (`comment_ids`), and when
    there is none to fix; with 409 when there is no saved model connection (`field: connection`) and
    when a run is already waiting or running; and with 429 after six requests in
    a minute. Nothing is sent to the model until the job runs.
    """
    article = owned_article(session, project_id, article_id, user)
    request = choose_comments(session, article, body.comment_ids)
    ConnectionStore(session, secrets=runtime.secrets, clock=runtime.clock).required(user.id)
    job = enqueue_edits(session, article, request, user_id=user.id, clock=runtime.clock)
    return FixStarted(job_id=job.id)


@router.delete("/comments/fix", operation_id="cancel_fixes", status_code=204)
def cancel_fixes(project_id: str, article_id: str, user: CurrentUser, session: SessionDep) -> None:
    """Stop the run that is waiting or running. Edits it already stored stay.

    Answers 204, also when there is none.
    """
    article = owned_article(session, project_id, article_id, user)
    queue = JobQueue(session)
    live = queue.active(edit_key(article.id))
    if live is not None:
        queue.cancel(live)


@router.put(
    "/comments/{comment_id}",
    operation_id="put_comment",
    status_code=201,
    responses={200: {"model": CommentOut, "description": "The comment was already there."}},
)
def put_comment(
    project_id: str,
    article_id: str,
    comment_id: str,
    body: PutCommentRequest,
    response: Response,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> CommentOut:
    """Make the comment, or change its words.

    Answers 201 when it was made and 200 when it was there. A comment keeps the
    `quote` it was made with. Changing the words of a comment rejects the edits
    waiting for it and makes it wait again. A comment whose `scope` is `article` is a
    note on the whole article: it has no quote, and changing its words discards the
    revision of the article that was waiting to answer it. Refused with 422 for an id
    that is not a UUID, words that are empty or over 2,000 characters, and a quote on a
    note on the whole article (`quote`), and with 409 over 200 comments in the article,
    for new words on a comment whose edit or revision was accepted, and for a `scope`
    other than the comment was made with.
    """
    article = owned_article(session, project_id, article_id, user)
    ledger = CommentLedger(session)
    ledger.lock(article)
    comment, made = ledger.put(
        article, comment_id, body.body, body.quote, runtime.clock(), scope=body.scope
    )
    if not made:
        response.status_code = 200
    return comment_out(comment)


@router.delete("/comments/{comment_id}", operation_id="delete_comment", status_code=204)
def delete_comment(
    project_id: str,
    article_id: str,
    comment_id: str,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> None:
    """Remove the comment, and the edits that answered only it, whatever became of them. Its mark
    stays in the document until the editor removes it. A revision of the article that was
    waiting to answer a note on the whole article is discarded with it."""
    article = owned_article(session, project_id, article_id, user)
    ledger = CommentLedger(session)
    ledger.lock(article)
    ledger.delete(article, comment_id, runtime.clock())


@router.post("/proposals/decisions", operation_id="decide_proposals")
def decide_proposals(
    project_id: str,
    article_id: str,
    body: ProposalDecisions,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> CommentList:
    """Record what the writer decided about edits, in order, and answer as the comment list does.

    All or nothing: a decision that is not allowed for the edit's status refuses
    the request with 409, and an edit that is not the article's with 404, and
    none of the decisions is kept.
    """
    article = owned_article(session, project_id, article_id, user)
    CommentLedger(session).lock(article)
    decide(
        ProposalLedger(session),
        article,
        [(item.proposal_id, item.decision) for item in body.decisions],
        runtime.clock(),
    )
    return comment_list(session, article)


__all__ = ["router"]
