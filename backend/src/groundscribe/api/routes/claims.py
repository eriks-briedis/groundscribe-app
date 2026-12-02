"""An article's claims: read them, link evidence, resolve findings.

Nothing here calls a model, and nothing blocks saving or export: a claim's
state is information for the writer. The routes that change a claim take the
article's lock first, as a save does, so a change cannot interleave with the
save that reconciles the claims with the document.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Response

from groundscribe.api.claim_access import (
    author_stamp,
    check_status_out,
    claim_detail,
    claims_out,
    counts_out,
    single_claim_out,
)
from groundscribe.api.claim_schemas import (
    AttachEvidenceRequest,
    CheckClaimsRequest,
    CheckStarted,
    ClaimDetail,
    ClaimList,
    ClaimOut,
    EvidenceCandidates,
    ResolveClaimRequest,
    UnreadableSource,
)
from groundscribe.api.deps import CurrentUser, ReadSessionDep, RuntimeDep, SessionDep
from groundscribe.api.project_access import owned_article, owned_project
from groundscribe.api.source_access import search_hit, source_library
from groundscribe.api.source_schemas import SourceRef
from groundscribe.checking.request import CheckRequest, enqueue_check
from groundscribe.claims import resolution
from groundscribe.claims.errors import NotPending
from groundscribe.claims.evidence import EvidenceLinks
from groundscribe.claims.ledger import ClaimLedger
from groundscribe.connections.store import ConnectionStore
from groundscribe.projects.access import article_in_project
from groundscribe.sources.enums import RevisionStatus, SourceRole
from groundscribe.sources.search import search

router = APIRouter(prefix="/projects/{project_id}/articles/{article_id}/claims", tags=["claims"])

#: How a request that links a passage the claim already holds is answered.
_ALREADY_LINKED: dict[int | str, dict[str, Any]] = {
    200: {"model": ClaimOut, "description": "The passage was already linked."}
}


@router.get("", operation_id="list_claims")
def list_claims(
    project_id: str,
    article_id: str,
    user: CurrentUser,
    session: ReadSessionDep,
    include: Annotated[Literal["detached"] | None, Query()] = None,
) -> ClaimList:
    """The claims marked in the current document, oldest first.

    ``counts`` tallies those claims by state. With ``include=detached`` the
    claims whose mark has left the document are listed too, flagged by
    ``attached``; they are not counted. ``pending`` holds the claims a check
    found that are not marked yet, and ``check`` says whether a check is
    waiting or running and how the last one ended.
    """
    article = owned_article(session, project_id, article_id, user)
    ledger = ClaimLedger(session)
    claims = ledger.listing(article)
    shown = claims if include == "detached" else [claim for claim in claims if claim.attached]
    return ClaimList(
        counts=counts_out(claims),
        claims=claims_out(session, article, shown),
        pending=claims_out(session, article, ledger.pending(article)),
        check=check_status_out(session, article),
    )


@router.post("/check", operation_id="check_claims", status_code=202)
def check_claims(
    project_id: str,
    article_id: str,
    body: CheckClaimsRequest,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> CheckStarted:
    """Ask for a check of the article's claims against its sources, by the saved model.

    Answers 202 with the job to follow. Refused with 409 (`field: connection`) when there is
    no saved model connection and with 429 after six requests in a minute. A check still
    waiting is replaced by this request; one already running is not
    interrupted, and its job is the one returned. Nothing is sent to the model
    until the job runs, and saving and editing never wait for it.
    """
    article = owned_article(session, project_id, article_id, user)
    request = CheckRequest.of(body.scope, body.claim_ids)
    ConnectionStore(session, secrets=runtime.secrets, clock=runtime.clock).required(user.id)
    job = enqueue_check(session, article, request, user_id=user.id, clock=runtime.clock)
    return CheckStarted(job_id=job.id)


@router.delete("/{claim_id}", operation_id="discard_claim", status_code=204)
def discard_claim(
    project_id: str,
    article_id: str,
    claim_id: str,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> None:
    """Delete a claim a check found that the web app could not mark in the article.

    Refused with 409 for any claim that is, or was, part of the article.
    """
    article = owned_article(session, project_id, article_id, user)
    ledger = ClaimLedger(session)
    ledger.lock(article)
    claim = ledger.get(article, claim_id)
    if not ledger.is_pending(claim):
        raise NotPending()
    ledger.discard(claim)


@router.get("/{claim_id}", operation_id="get_claim")
def get_claim(
    project_id: str, article_id: str, claim_id: str, user: CurrentUser, session: ReadSessionDep
) -> ClaimDetail:
    """The claim with its history, oldest event first."""
    article = owned_article(session, project_id, article_id, user)
    return claim_detail(session, ClaimLedger(session).get(article, claim_id))


@router.post(
    "/{claim_id}/evidence",
    operation_id="attach_evidence",
    status_code=201,
    responses=_ALREADY_LINKED,
)
def attach_evidence(
    project_id: str,
    article_id: str,
    claim_id: str,
    body: AttachEvidenceRequest,
    response: Response,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> ClaimOut:
    """Link a passage of a source to the claim, as the writer's own citation.

    A link says where to look; it does not say the passage supports the
    sentence. With a segment the claim waits for a check; a whole file, for
    sources that cannot be read, needs a ``note`` and counts as linked.
    """
    project = owned_project(session, project_id, user)
    article = article_in_project(session, project, article_id)
    ledger = ClaimLedger(session)
    ledger.lock(article)
    claim = ledger.get(article, claim_id)
    library = source_library(session, runtime)
    source = library.get(project, body.source_id)
    links = EvidenceLinks(session)
    passage = links.passage(
        source, library.revision(source, body.revision_ordinal), body.segment_ordinal
    )
    created = links.attach_by_author(
        claim,
        passage,
        quote=body.quote,
        note=body.note,
        stamp=author_stamp(session, runtime, article),
    )
    if not created:
        response.status_code = 200
    return single_claim_out(session, claim)


@router.delete("/{claim_id}/evidence/{evidence_id}", operation_id="remove_evidence")
def remove_evidence(
    project_id: str,
    article_id: str,
    claim_id: str,
    evidence_id: str,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> ClaimOut:
    """Take a link off the claim."""
    article = owned_article(session, project_id, article_id, user)
    ledger = ClaimLedger(session)
    ledger.lock(article)
    claim = ledger.get(article, claim_id)
    EvidenceLinks(session).remove(claim, evidence_id, author_stamp(session, runtime, article))
    return single_claim_out(session, claim)


@router.post("/{claim_id}/resolve", operation_id="resolve_claim")
def resolve_claim(
    project_id: str,
    article_id: str,
    claim_id: str,
    body: ResolveClaimRequest,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> ClaimOut:
    """Keep the sentence as written. The finding stays in the history.

    Refused with 409 for a claim that is linked or already resolved.
    """
    article = owned_article(session, project_id, article_id, user)
    ledger = ClaimLedger(session)
    ledger.lock(article)
    claim = ledger.get(article, claim_id)
    resolution.resolve(
        session, claim, body.reason, body.note, author_stamp(session, runtime, article)
    )
    return single_claim_out(session, claim)


@router.post("/{claim_id}/reopen", operation_id="reopen_claim")
def reopen_claim(
    project_id: str,
    article_id: str,
    claim_id: str,
    user: CurrentUser,
    session: SessionDep,
    runtime: RuntimeDep,
) -> ClaimOut:
    """Open a resolved claim again. Refused with 409 unless it is resolved."""
    article = owned_article(session, project_id, article_id, user)
    ledger = ClaimLedger(session)
    ledger.lock(article)
    claim = ledger.get(article, claim_id)
    resolution.reopen(session, claim, author_stamp(session, runtime, article))
    return single_claim_out(session, claim)


@router.get("/{claim_id}/candidates", operation_id="suggest_evidence")
def suggest_evidence(
    project_id: str,
    article_id: str,
    claim_id: str,
    user: CurrentUser,
    session: ReadSessionDep,
    runtime: RuntimeDep,
    q: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=20)] = 8,
) -> EvidenceCandidates:
    """Passages of the project's sources that may bear on the claim.

    Ranked for ``q``, or for the claim's own words when there is none. Files
    that cannot be read as text are listed apart: they can be linked by hand.
    """
    project = owned_project(session, project_id, user)
    article = article_in_project(session, project, article_id)
    claim = ClaimLedger(session).get(article, claim_id)
    found = search(session, project, claim.text if q is None else q, limit=limit)
    return EvidenceCandidates(
        hits=[search_hit(hit) for hit in found],
        unreadable=[
            UnreadableSource(
                source=SourceRef(id=source.id, name=source.name),
                revision_ordinal=revision.ordinal,
            )
            for source, revision in source_library(session, runtime).listing(project)
            if source.role is SourceRole.SOURCE and revision.status is RevisionStatus.UNREADABLE
        ],
    )


__all__ = ["router"]
