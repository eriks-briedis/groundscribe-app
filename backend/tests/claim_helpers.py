"""What the claim tests share: an article saved and read back, and the routes as called."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from account_helpers import Browser, ClientResponse
from document_helpers import claimed, doc, heading
from groundscribe.app.runtime import Runtime
from groundscribe.claims.enums import CheckOutcome, ClaimKind
from groundscribe.claims.hashing import claim_hash
from groundscribe.claims.ledger import ClaimLedger
from groundscribe.claims.models import Claim, ClaimEvent
from groundscribe.document import Document
from project_helpers import create_project, saved
from source_helpers import read_sources, replace, source, uploaded

CLAIM = "claim00001"
OTHER = "claim00002"

PASSED = "6 of 10 tests passed"
NOTES = (
    "# Run\n\nSuite: retrieval-v2. 6 of 10 tests passed.\n\nThe reranker was off for this run.\n"
)


def article(sentence: str = PASSED, *, claim_id: str = CLAIM) -> Document:
    """A document with one claim: the heading, then a paragraph that marks ``sentence``."""
    return doc(
        heading(1, "Notes on a failed retrieval eval"),
        claimed(2, claim_id, sentence, before="We reran the suite: "),
    )


def two_claims() -> Document:
    """A document with two claims: ``CLAIM`` and ``OTHER``."""
    return doc(
        heading(1, "Notes on a failed retrieval eval"),
        claimed(2, CLAIM, PASSED),
        claimed(3, OTHER, "The reranker was off for this run"),
    )


class Article:
    """A project the test saves documents to, with the claims the saves left."""

    def __init__(
        self, browser: Browser, runtime: Runtime, document: Document | None = None
    ) -> None:
        self.browser = browser
        self.runtime = runtime
        project = create_project(browser, **({} if document is None else {"document": document}))
        self.id: str = project["id"]
        opened = browser.get(f"/projects/{self.id}/document").json()
        self.etag: str = opened["etag"]

    def save(self, document: Document, **flags: bool) -> dict[str, Any]:
        result = saved(self.browser, self.id, document, self.etag, **flags)
        self.etag = result["etag"]
        return result

    def claims(self, include: str | None = None) -> dict[str, Any]:
        response = self.browser.get(
            f"/projects/{self.id}/claims", params={"include": include} if include else None
        )
        assert response.status_code == 200, response.text
        return dict(response.json())

    def claim(self, claim_id: str = CLAIM) -> dict[str, Any]:
        response = self.browser.get(f"/projects/{self.id}/claims/{claim_id}")
        assert response.status_code == 200, response.text
        return dict(response.json())

    def history(self, claim_id: str = CLAIM) -> list[tuple[str, str]]:
        """What happened to the claim, oldest first: each event's kind and sentence."""
        return [(event["kind"], event["summary"]) for event in self.claim(claim_id)["events"]]

    def state(self, claim_id: str = CLAIM) -> str:
        return str(self.claim(claim_id)["state"])

    def check(
        self,
        outcome: CheckOutcome,
        *,
        claim_id: str = CLAIM,
        reason: str = "The linked passage gives the same count.",
        revision_ordinal: int = 1,
    ) -> None:
        """Record a check's outcome the way the later checking step will."""
        with self.runtime.transaction() as session:
            claim = session.get_one(Claim, claim_id)
            assert ClaimLedger(session).record_check(
                claim,
                text_hash=claim_hash(claim.text),
                outcome=outcome,
                reason=reason,
                kind=ClaimKind.FACTUAL,
                revision_ordinal=revision_ordinal,
                checked_by="example-model via My model",
                summary=f"Checked: {outcome.value}",
                now=self.runtime.clock(),
            )

    def add_source(
        self, name: str = "eval-run-notes.md", data: bytes = NOTES.encode(), **options: Any
    ) -> dict[str, Any]:
        """A source added and read; it as the sources route shows it."""
        added = uploaded(self.browser, self.id, name, data, **options)
        read_sources(self.runtime)
        return source(self.browser, self.id, added["id"])

    def replace_source(
        self, found: dict[str, Any], data: bytes, name: str = "eval-run-notes.md"
    ) -> dict[str, Any]:
        """A new revision of the source, added and read."""
        assert replace(self.browser, self.id, found["id"], name, data).status_code == 201
        read_sources(self.runtime)
        return source(self.browser, self.id, found["id"])

    def url(self, claim_id: str = CLAIM, *tail: str) -> str:
        return "/".join([f"/projects/{self.id}/claims/{claim_id}", *tail])

    def attach(self, claim_id: str = CLAIM, **body: Any) -> ClientResponse:
        return self.browser.post(self.url(claim_id, "evidence"), json=body)

    def resolve(self, claim_id: str = CLAIM, **body: Any) -> ClientResponse:
        return self.browser.post(self.url(claim_id, "resolve"), json=body)


def passage(source: dict[str, Any], segment_ordinal: int | None, **extra: Any) -> dict[str, Any]:
    """The body that links ``segment_ordinal`` of a source's current revision."""
    return {
        "source_id": source["id"],
        "revision_ordinal": source["revision"]["ordinal"],
        "segment_ordinal": segment_ordinal,
        **extra,
    }


def events_of(runtime: Runtime, claim_id: str = CLAIM) -> list[ClaimEvent]:
    with runtime.read_transaction() as session:
        return list(
            session.scalars(
                select(ClaimEvent)
                .where(ClaimEvent.claim_id == claim_id)
                .order_by(ClaimEvent.sequence)
            )
        )


__all__ = [
    "CLAIM",
    "NOTES",
    "OTHER",
    "PASSED",
    "Article",
    "article",
    "events_of",
    "passage",
    "two_claims",
]
