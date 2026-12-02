"""Claims over HTTP: lists, counts, one claim with its history, and where evidence may be."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import event, func, select

from account_helpers import Browser, SteppedClock
from claim_helpers import CLAIM, NOTES, OTHER, PASSED, Article, article, passage, two_claims
from document_helpers import claimed, doc, paragraph
from groundscribe.app.runtime import Runtime
from groundscribe.claims.enums import CheckOutcome, ClaimKind, ClaimOrigin
from groundscribe.claims.hashing import claim_hash
from groundscribe.claims.ledger import ClaimLedger
from groundscribe.claims.models import Claim, ClaimEvent, ClaimEvidence, PendingAnchor
from groundscribe.projects.models import Article as ArticleRow
from project_helpers import article_path, create_article, create_project, open_document, saved
from source_helpers import pdf

STATES = (
    "unchecked",
    "evidence_linked",
    "needs_rechecking",
    "unsupported",
    "contradicted",
    "resolved",
)
PNG = b"\x89PNG\r\n\x1a\n"


# ---------------------------------------------------------------- the list


def test_an_article_with_no_claims_lists_none_and_counts_every_state_as_zero(
    writer: Browser,
) -> None:
    project = create_project(writer)

    response = writer.get(f"{article_path(project)}/claims")

    assert response.status_code == 200
    assert response.json() == {
        "counts": dict.fromkeys(STATES, 0),
        "claims": [],
        "pending": [],
        "check": {"running_job_id": None, "last": None},
    }


def test_the_list_counts_the_attached_claims_by_state(writer: Browser, runtime: Runtime) -> None:
    started = Article(writer, runtime, _five_claims())
    started.check(CheckOutcome.EVIDENCE_LINKED, claim_id="claim00001")
    started.check(CheckOutcome.UNSUPPORTED, claim_id="claim00002")
    started.check(CheckOutcome.CONTRADICTED, claim_id="claim00003")
    started.check(CheckOutcome.CONTRADICTED, claim_id="claim00004")
    assert started.resolve("claim00004", reason="source_wrong").status_code == 200

    listed = started.claims()

    assert listed["counts"] == {
        "unchecked": 1,
        "evidence_linked": 1,
        "needs_rechecking": 0,
        "unsupported": 1,
        "contradicted": 1,
        "resolved": 1,
    }
    assert len(listed["claims"]) == 5


def _five_claims() -> dict[str, Any]:
    return doc(
        *(claimed(number, f"claim0000{number}", f"Sentence {number}") for number in range(1, 6))
    )


def test_claims_are_listed_by_when_they_were_made_and_then_by_id(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    started = Article(writer, runtime)
    started.save(doc(claimed(1, "claim00009", "Second to last")))
    clock.advance(minutes=1)
    started.save(
        doc(
            claimed(1, "claim00009", "Second to last"),
            claimed(2, "claim00008", "Newest"),
            claimed(3, "claim00007", "Newest too"),
        )
    )

    ids = [found["id"] for found in started.claims()["claims"]]

    assert ids == ["claim00009", "claim00007", "claim00008"]


def test_detached_claims_are_listed_only_when_asked_for_and_never_counted(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime, two_claims())
    started.save(doc(claimed(2, CLAIM, PASSED)), checkpoint=True)

    plain = started.claims()
    with_detached = started.claims("detached")

    assert [found["id"] for found in plain["claims"]] == [CLAIM]
    assert [(found["id"], found["attached"]) for found in with_detached["claims"]] == [
        (CLAIM, True),
        (OTHER, False),
    ]
    assert with_detached["counts"] == plain["counts"]
    assert plain["counts"]["unchecked"] == 1


def test_an_include_other_than_detached_is_refused(writer: Browser) -> None:
    project = create_project(writer)

    assert writer.get(f"{article_path(project)}/claims?include=everything").status_code == 422


def test_a_claim_is_listed_with_exactly_these_fields(writer: Browser, runtime: Runtime) -> None:
    started = Article(writer, runtime, article())

    (found,) = started.claims()["claims"]

    assert set(found) == {
        "id",
        "text",
        "state",
        "kind",
        "origin",
        "reason",
        "attached",
        "pending_anchor",
        "checked_at",
        "checked_revision_ordinal",
        "checked_by",
        "resolution",
        "evidence",
        "updated_at",
    }


def test_a_check_leaves_its_mark_on_the_claim(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    started = Article(writer, runtime, article())
    clock.advance(minutes=5)

    started.check(CheckOutcome.CONTRADICTED, reason="The source reports 6 of 10.")

    found = started.claim()
    assert (found["state"], found["kind"], found["reason"]) == (
        "contradicted",
        "factual",
        "The source reports 6 of 10.",
    )
    assert (found["checked_at"], found["checked_revision_ordinal"], found["checked_by"]) == (
        "2026-03-04T12:05:00Z",
        1,
        "example-model via My model",
    )
    assert started.history()[-1] == ("checked", "Checked: contradicted")
    assert [e["actor"] for e in started.claim()["events"]] == ["author", "model"]


# ---------------------------------------------------------------- one claim


def test_a_claim_comes_with_its_history_oldest_first(writer: Browser, runtime: Runtime) -> None:
    started = Article(writer, runtime, article())
    started.check(CheckOutcome.EVIDENCE_LINKED)
    started.save(article("9 of 10 tests passed"), checkpoint=True)

    found = started.claim()

    assert [event["sequence"] for event in found["events"]] == [1, 2, 3]
    assert [event["kind"] for event in found["events"]] == ["created", "checked", "edited"]
    assert set(found["events"][0]) == {
        "sequence",
        "kind",
        "revision_ordinal",
        "actor",
        "summary",
        "created_at",
    }
    assert [event["revision_ordinal"] for event in found["events"]] == [1, 1, 2]
    assert set(found) == {*started.claims()["claims"][0], "events"}


def test_a_claim_that_does_not_exist_is_not_found(writer: Browser) -> None:
    project = create_project(writer)

    response = writer.get(f"{article_path(project)}/claims/claim00009")

    assert (response.status_code, response.json()) == (404, {"detail": "No such claim."})


def _every_route_of_a_claim(writer: Browser, base: str) -> list[Any]:
    return [
        writer.get(base),
        writer.post(
            f"{base}/evidence", json={"source_id": "x", "revision_ordinal": 1, "segment_ordinal": 0}
        ),
        writer.delete(f"{base}/evidence/anything"),
        writer.post(f"{base}/resolve", json={"reason": "source_wrong"}),
        writer.post(f"{base}/reopen"),
        writer.get(f"{base}/candidates"),
    ]


def test_a_claim_is_found_only_in_its_own_article(writer: Browser, runtime: Runtime) -> None:
    started = Article(writer, runtime, article())
    other = Article(writer, runtime)

    answers = _every_route_of_a_claim(writer, other.url(CLAIM))

    assert [(a.status_code, a.json()) for a in answers] == [
        (404, {"detail": "No such claim."})
    ] * len(answers)
    assert started.state() == "unchecked"


def test_a_claim_is_not_found_in_another_article_of_its_project(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime, article())
    second = create_article(writer, started.project)

    answers = _every_route_of_a_claim(
        writer, f"{article_path(started.project, second)}/claims/{CLAIM}"
    )

    assert [(a.status_code, a.json()) for a in answers] == [
        (404, {"detail": "No such claim."})
    ] * len(answers)
    assert started.state() == "unchecked"
    assert writer.get(f"{article_path(started.project, second)}/claims").json()["claims"] == []


# ---------------------------------------------------------------- where evidence may be


def test_candidates_are_the_passages_that_best_match_the_claims_own_words(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime, article())
    notes = started.add_source()

    response = writer.get(started.url(CLAIM, "candidates"))

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"hits", "unreadable"}
    top = body["hits"][0]
    assert top["source"] == {"id": notes["id"], "name": "eval-run-notes.md"}
    assert (top["revision_ordinal"], top["segment"]["ordinal"]) == (1, 1)
    assert top["segment"]["text"] == "Suite: retrieval-v2. 6 of 10 tests passed."
    assert set(top) == {"source", "revision_ordinal", "segment", "score"}


def test_candidates_have_the_shape_of_a_source_search(writer: Browser, runtime: Runtime) -> None:
    started = Article(writer, runtime, article())
    started.add_source()

    candidates = writer.get(started.url(CLAIM, "candidates"), params={"q": "reranker"}).json()
    searched = writer.get(
        f"/projects/{started.project_id}/sources/search", params={"q": "reranker"}
    ).json()

    assert candidates["hits"] == searched
    assert [hit["segment"]["ordinal"] for hit in searched] == [2]


def test_a_query_takes_the_place_of_the_claims_words(writer: Browser, runtime: Runtime) -> None:
    started = Article(writer, runtime, article())
    started.add_source()

    by_claim = writer.get(started.url(CLAIM, "candidates")).json()["hits"]
    by_query = writer.get(started.url(CLAIM, "candidates"), params={"q": "reranker"}).json()["hits"]

    assert by_claim[0]["segment"]["ordinal"] == 1
    assert [hit["segment"]["ordinal"] for hit in by_query] == [2]


def test_the_number_of_candidates_is_limited(writer: Browser, runtime: Runtime) -> None:
    started = Article(writer, runtime, article())
    started.add_source(
        "runs.md", "\n\n".join(f"Run {n}: 6 of 10 tests passed." for n in range(30)).encode()
    )

    default = writer.get(started.url(CLAIM, "candidates")).json()["hits"]
    three = writer.get(started.url(CLAIM, "candidates"), params={"limit": 3}).json()["hits"]
    most = writer.get(started.url(CLAIM, "candidates"), params={"limit": 20}).json()["hits"]

    assert (len(default), len(three), len(most)) == (8, 3, 20)


@pytest.mark.parametrize(
    "query", [{"q": ""}, {"q": "x" * 201}, {"limit": 0}, {"limit": 21}, {"limit": "many"}]
)
def test_a_query_or_limit_out_of_bounds_is_refused(
    writer: Browser, runtime: Runtime, query: dict[str, Any]
) -> None:
    started = Article(writer, runtime, article())

    assert writer.get(started.url(CLAIM, "candidates"), params=query).status_code == 422


def test_files_that_cannot_be_read_are_offered_to_be_linked_by_hand(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime, article())
    photo = started.add_source("whiteboard-photo.png", PNG)
    started.add_source("design-doc.pdf", pdf("Target: p95 latency under 200 ms."))

    body = writer.get(started.url(CLAIM, "candidates")).json()

    assert body["unreadable"] == [
        {"source": {"id": photo["id"], "name": "whiteboard-photo.png"}, "revision_ordinal": 1}
    ]


def test_a_draft_is_neither_a_passage_nor_an_unreadable_file_to_link(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime, article())
    started.add_source("old-draft.md", NOTES.encode(), role="draft")
    started.add_source("old-photo.png", PNG, role="draft")

    body = writer.get(started.url(CLAIM, "candidates")).json()

    assert body == {"hits": [], "unreadable": []}


def test_a_claim_with_no_words_in_common_with_any_source_has_no_candidates(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime, article("Quarterly revenue doubled"))
    started.add_source()

    assert writer.get(started.url(CLAIM, "candidates")).json()["hits"] == []


# ---------------------------------------------------------------- what the article says


def _findings(browser: Browser, started: Article) -> dict[str, int]:
    return dict(open_document(browser, started.project)["article"]["findings"])


def _states_in_an_article(writer: Browser, runtime: Runtime) -> Article:
    """Two contradicted, one unsupported, one to recheck, one linked, one resolved and one gone."""
    claims = [f"claim0000{number}" for number in range(1, 8)]
    started = Article(
        writer,
        runtime,
        doc(
            *(
                claimed(number, claim_id, f"Sentence {number}")
                for number, claim_id in enumerate(claims, 1)
            )
        ),
    )
    for claim_id, outcome in zip(
        claims,
        [
            CheckOutcome.CONTRADICTED,
            CheckOutcome.CONTRADICTED,
            CheckOutcome.UNSUPPORTED,
            CheckOutcome.EVIDENCE_LINKED,
            CheckOutcome.EVIDENCE_LINKED,
            CheckOutcome.CONTRADICTED,
            CheckOutcome.UNSUPPORTED,
        ],
        strict=True,
    ):
        started.check(outcome, claim_id=claim_id)
    started.resolve("claim00006", reason="source_wrong")
    started.save(
        doc(
            *(
                claimed(number, claim_id, f"Sentence {number}" if number != 5 else "Reworded five")
                for number, claim_id in enumerate(claims[:6], 1)
            )
        )
    )
    return started


def test_an_articles_findings_tally_its_attached_claims_that_want_attention(
    writer: Browser, runtime: Runtime
) -> None:
    started = _states_in_an_article(writer, runtime)

    assert _findings(writer, started) == {
        "contradicted": 2,
        "unsupported": 1,
        "needs_rechecking": 1,
    }


def test_every_answer_that_describes_an_article_carries_its_findings(
    writer: Browser, runtime: Runtime
) -> None:
    started = _states_in_an_article(writer, runtime)
    expected = {"contradicted": 2, "unsupported": 1, "needs_rechecking": 1}

    renamed = writer.patch(started.path, json={"title": "Renamed"}).json()
    opened = open_document(writer, started.project)["article"]
    after_save = started.save(article("9 of 10 tests passed"), checkpoint=True)["article"]
    after_restore = writer.post(
        f"{started.path}/revisions/1/restore", json={"base_etag": started.etag}
    ).json()["article"]

    assert renamed["findings"] == opened["findings"] == expected
    assert after_save["findings"] == {"contradicted": 0, "unsupported": 0, "needs_rechecking": 1}
    assert after_restore["findings"] == {"contradicted": 2, "unsupported": 2, "needs_rechecking": 0}


def test_a_new_article_has_no_findings_whatever_its_document_marks(writer: Browser) -> None:
    created = create_project(writer, document=article())["article"]

    assert created["findings"] == {"contradicted": 0, "unsupported": 0, "needs_rechecking": 0}
    assert create_project(writer)["article"]["findings"] == created["findings"]
    assert (
        create_article(writer, create_project(writer), document=article())["findings"]
        == (created["findings"])
    )


def test_findings_are_not_shared_between_articles(writer: Browser, runtime: Runtime) -> None:
    started = _states_in_an_article(writer, runtime)
    quiet = Article(writer, runtime, article(claim_id="claim00099"))
    neighbour = create_article(writer, started.project, document=article(claim_id="claim00098"))

    assert _findings(writer, quiet) == {
        "contradicted": 0,
        "unsupported": 0,
        "needs_rechecking": 0,
    }
    assert _findings(writer, started)["contradicted"] == 2
    own = open_document(writer, started.project, neighbour)["article"]
    assert own["findings"] == {"contradicted": 0, "unsupported": 0, "needs_rechecking": 0}


def _statements(runtime: Runtime, action: Callable[[], object]) -> int:
    statements: list[str] = []

    def record(*arguments: object) -> None:
        statements.append(str(arguments[2]))

    event.listen(runtime.engine, "before_cursor_execute", record)
    try:
        action()
    finally:
        event.remove(runtime.engine, "before_cursor_execute", record)
    return len(statements)


def test_listing_projects_takes_as_many_queries_for_many_as_for_one(
    writer: Browser, runtime: Runtime
) -> None:
    Article(writer, runtime, article(claim_id="claim00010"))
    for_one = _statements(runtime, lambda: writer.get("/projects"))

    for number in range(11, 16):
        started = Article(writer, runtime, article(claim_id=f"claim000{number}"))
        started.check(CheckOutcome.CONTRADICTED, claim_id=f"claim000{number}")

    assert _statements(runtime, lambda: writer.get("/projects")) == for_one


def test_listing_the_claims_takes_as_many_queries_for_a_hundred_with_evidence_as_for_one(
    writer: Browser, runtime: Runtime
) -> None:
    few, many = Article(writer, runtime), Article(writer, runtime)
    notes = {started: started.add_source() for started in (few, many)}
    for started, count in ((few, 1), (many, 100)):
        started.save(
            doc(*(claimed(n + 1, f"c{n:09d}", f"Sentence {n}") for n in range(count)))
            if started is many
            else doc(claimed(1, "f000000000", "Sentence 0"))
        )
        for found in started.claims()["claims"]:
            assert started.attach(found["id"], **passage(notes[started], 1)).status_code == 201

    one = _statements(runtime, lambda: few.claims())
    hundred = _statements(runtime, lambda: many.claims())

    assert len(many.claims()["claims"]) == 100
    assert all(len(found["evidence"]) == 1 for found in many.claims()["claims"])
    assert hundred == one


# ---------------------------------------------------------------- what is not written


def test_deleting_a_project_deletes_its_claims_with_their_links_and_history(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime, article())
    notes = started.add_source()
    started.attach(**passage(notes, 1))
    survivor = Article(writer, runtime, article(claim_id="claim00077"))

    assert writer.delete(f"/projects/{started.project_id}").status_code == 204

    with runtime.read_transaction() as session:
        for model in (Claim, ClaimEvidence, ClaimEvent):
            assert session.execute(select(func.count()).select_from(model)).scalar_one() == (
                1 if model is not ClaimEvidence else 0
            )
        assert session.scalars(select(Claim.id)).all() == ["claim00077"]
    assert survivor.state("claim00077") == "unchecked"


def test_deleting_a_source_deletes_the_links_to_it_and_nothing_else(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime, article())
    notes = started.add_source()
    started.attach(**passage(notes, 1))

    writer.delete(f"/projects/{started.project_id}/sources/{notes['id']}")

    with runtime.read_transaction() as session:
        assert session.execute(select(func.count()).select_from(ClaimEvidence)).scalar_one() == 0
        assert session.execute(select(func.count()).select_from(Claim)).scalar_one() == 1
        assert session.execute(select(func.count()).select_from(ClaimEvent)).scalar_one() == 2


# ---------------------------------------------------------------- claims a model may suggest


def test_a_claim_that_waits_to_be_marked_is_shown_with_where_it_will_go(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime)
    anchor: PendingAnchor = {"block_id": "b000000002", "start": 4, "end": 24, "quote": PASSED}
    with runtime.transaction() as session:
        pending = ClaimLedger(session).create_pending(
            session.get_one(ArticleRow, started.id),
            text=PASSED,
            anchor=anchor,
            origin=ClaimOrigin.MODEL_DRAFT,
            kind=ClaimKind.FACTUAL,
            summary="Drafted by the model.",
            revision_ordinal=1,
            now=runtime.clock(),
        )
        pending_id = pending.id

    found = started.claims("detached")["claims"]

    assert [(c["id"], c["attached"], c["origin"], c["kind"]) for c in found] == [
        (pending_id, False, "model_draft", "factual")
    ]
    assert found[0]["pending_anchor"] == anchor
    assert started.claims()["claims"] == []
    assert started.claims()["counts"]["unchecked"] == 0


def test_a_check_for_words_that_have_since_changed_is_not_recorded(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime, article())
    started.save(article("9 of 10 tests passed"), checkpoint=True)
    with runtime.transaction() as session:
        recorded = ClaimLedger(session).record_check(
            session.get_one(Claim, CLAIM),
            text_hash=claim_hash(PASSED),
            outcome=CheckOutcome.CONTRADICTED,
            reason="The source reports 6 of 10.",
            kind=ClaimKind.FACTUAL,
            revision_ordinal=1,
            checked_by="example-model via My model",
            summary="Checked: contradicted",
            now=runtime.clock(),
        )

    assert recorded is False
    found = started.claim()
    assert (found["state"], found["checked_at"]) == ("unchecked", None)
    assert [kind for kind, _ in started.history()] == ["created", "edited"]


def test_a_check_leaves_a_resolved_claim_resolved_and_keeps_what_it_found(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime, article())
    started.resolve(reason="source_wrong")

    started.check(CheckOutcome.CONTRADICTED, reason="The source reports 6 of 10.")

    found = started.claim()
    assert (found["state"], found["checked_by"]) == ("resolved", "example-model via My model")
    assert found["resolution"]["reason"] == "source_wrong"
    with runtime.read_transaction() as session:
        row = session.get_one(Claim, CLAIM)
        assert (row.checked_state, row.checked_reason) == (
            CheckOutcome.CONTRADICTED,
            "The source reports 6 of 10.",
        )


def test_saved_text_without_claims_leaves_no_trace(writer: Browser, runtime: Runtime) -> None:
    started = Article(writer, runtime)

    saved(writer, started.project, doc(paragraph(1, "No claims here.")), started.etag)

    with runtime.read_transaction() as session:
        assert session.execute(select(func.count()).select_from(Claim)).scalar_one() == 0
