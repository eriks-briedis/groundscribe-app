"""Linking passages of sources to a claim, and taking the links off."""

from __future__ import annotations

from typing import Any

import pytest

from account_helpers import Browser, SteppedClock
from claim_helpers import CLAIM, NOTES, OTHER, Article, article, passage, two_claims
from groundscribe.app.runtime import Runtime
from groundscribe.claims.enums import CheckOutcome
from groundscribe.claims.evidence import locator_in_words
from source_helpers import pdf, read_sources, replace, uploaded

NOT_CHECKED = "Evidence was attached. It has not been checked against the sentence yet."
BY_HAND = "Linked by hand to a file that cannot be read as text, so it could not be checked."
PNG = b"\x89PNG\r\n\x1a\n"

#: Eleven passages, one more than a claim can hold.
MANY = "\n\n".join(f"Run {number}: 6 of 10 tests passed." for number in range(11)).encode()


def _started(writer: Browser, runtime: Runtime) -> tuple[Article, dict[str, Any]]:
    started = Article(writer, runtime, article())
    return started, started.add_source()


# ---------------------------------------------------------------- linking a passage


def test_linking_a_passage_adds_the_link_as_the_writers_own_citation(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _started(writer, runtime)

    response = started.attach(**passage(notes, 1, quote="6 of 10 tests passed"))

    assert response.status_code == 201
    link = response.json()["evidence"][0]
    assert set(link) == {
        "id",
        "source",
        "source_revision_ordinal",
        "segment_ordinal",
        "locator",
        "locator_kind",
        "segment_text",
        "quote",
        "note",
        "stance",
        "attached_by",
        "stale",
        "created_at",
    }
    assert {key: value for key, value in link.items() if key not in {"id", "created_at"}} == {
        "source": {"id": notes["id"], "name": "eval-run-notes.md"},
        "source_revision_ordinal": 1,
        "segment_ordinal": 1,
        "locator": {"line_start": 3, "line_end": 3},
        "locator_kind": "line",
        "segment_text": "Suite: retrieval-v2. 6 of 10 tests passed.",
        "quote": "6 of 10 tests passed",
        "note": None,
        "stance": "cited",
        "attached_by": "author",
        "stale": False,
    }
    assert started.claim()["evidence"] == [link]


def test_a_linked_passage_leaves_the_claim_waiting_for_a_check(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _started(writer, runtime)

    body = started.attach(**passage(notes, 1)).json()

    assert (body["state"], body["reason"]) == ("needs_rechecking", NOT_CHECKED)
    assert started.history()[-1] == (
        "evidence_attached",
        "You linked eval-run-notes.md, line 3.",
    )


@pytest.mark.parametrize(
    "outcome",
    [CheckOutcome.EVIDENCE_LINKED, CheckOutcome.UNSUPPORTED, CheckOutcome.CONTRADICTED],
)
def test_a_linked_passage_ends_the_standing_of_an_earlier_check(
    writer: Browser, runtime: Runtime, outcome: CheckOutcome
) -> None:
    started, notes = _started(writer, runtime)
    started.check(outcome)

    started.attach(**passage(notes, 1))

    assert started.state() == "needs_rechecking"


def test_a_resolved_claim_stays_resolved_when_a_passage_is_linked(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _started(writer, runtime)
    assert started.resolve(reason="source_wrong").status_code == 200

    body = started.attach(**passage(notes, 1)).json()

    assert body["state"] == "resolved"
    assert body["resolution"]["reason"] == "source_wrong"
    assert len(body["evidence"]) == 1


def test_a_quote_is_compared_with_whitespace_normalised(writer: Browser, runtime: Runtime) -> None:
    started, notes = _started(writer, runtime)

    response = started.attach(**passage(notes, 1, quote="6 of  10\n tests passed"))

    assert response.status_code == 201
    assert response.json()["evidence"][0]["quote"] == "6 of  10\n tests passed"


@pytest.mark.parametrize("quote", ["9 of 10 tests passed", "reranker"])
def test_a_quote_that_is_not_in_the_passage_is_refused_and_nothing_is_linked(
    writer: Browser, runtime: Runtime, quote: str
) -> None:
    started, notes = _started(writer, runtime)

    response = started.attach(**passage(notes, 1, quote=quote))

    assert response.status_code == 422
    assert response.json() == {
        "detail": "That quote does not appear in the passage.",
        "field": "quote",
    }
    assert started.claim()["evidence"] == []
    assert started.state() == "unchecked"


def test_a_blank_quote_is_no_quote(writer: Browser, runtime: Runtime) -> None:
    started, notes = _started(writer, runtime)

    response = started.attach(**passage(notes, 1, quote="   "))

    assert response.status_code == 201
    assert response.json()["evidence"][0]["quote"] is None


def test_a_passage_that_is_not_in_the_revision_is_not_found(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _started(writer, runtime)

    response = started.attach(**passage(notes, 9))

    assert (response.status_code, response.json()) == (404, {"detail": "No such passage."})


def test_a_revision_that_does_not_exist_is_not_found(writer: Browser, runtime: Runtime) -> None:
    started, notes = _started(writer, runtime)

    response = started.attach(**{**passage(notes, 1), "revision_ordinal": 7})

    assert (response.status_code, response.json()) == (404, {"detail": "No such revision."})


def test_a_source_of_another_project_is_not_found(writer: Browser, runtime: Runtime) -> None:
    started, _ = _started(writer, runtime)
    elsewhere = Article(writer, runtime).add_source()

    response = started.attach(**passage(elsewhere, 1))

    assert (response.status_code, response.json()) == (404, {"detail": "No such source."})


def test_a_replaced_revision_cannot_be_linked(writer: Browser, runtime: Runtime) -> None:
    started, notes = _started(writer, runtime)
    started.replace_source(notes, b"Suite: v3.")

    response = started.attach(**passage(notes, 0))

    assert response.status_code == 409
    assert response.json() == {
        "detail": "That version of the file has been replaced. Link the current one."
    }


def test_a_revision_that_has_not_been_read_has_no_passage_to_link(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime, article())
    waiting = uploaded(writer, started.project_id, "eval-run-notes.md", NOTES.encode())

    response = started.attach(source_id=waiting["id"], revision_ordinal=1, segment_ordinal=0)

    assert response.status_code == 409
    assert response.json() == {
        "detail": "This file has not been read, so a passage of it cannot be linked."
    }


def test_an_existing_draft_is_not_evidence(writer: Browser, runtime: Runtime) -> None:
    started = Article(writer, runtime, article())
    draft = started.add_source("old-draft.md", role="draft")

    response = started.attach(**passage(draft, 0))

    assert response.status_code == 409
    assert response.json() == {
        "detail": "A draft is not evidence. Make it a source to link its passages."
    }


@pytest.mark.parametrize(
    "body",
    [
        {"source_id": "x", "revision_ordinal": 0, "segment_ordinal": 0},
        {"source_id": "x", "revision_ordinal": 1, "segment_ordinal": -1},
        {"source_id": "x", "revision_ordinal": 1},
        {"revision_ordinal": 1, "segment_ordinal": 0},
    ],
)
def test_a_request_of_the_wrong_shape_is_refused_before_anything_is_looked_up(
    writer: Browser, runtime: Runtime, body: dict[str, Any]
) -> None:
    started = Article(writer, runtime, article())

    response = started.attach(**body)

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], list)


# ---------------------------------------------------------------- a whole file


def test_a_file_that_cannot_be_read_is_linked_whole_with_a_note(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime, article())
    photo = started.add_source("whiteboard-photo.png", PNG)
    assert photo["revision"]["status"] == "unreadable"

    response = started.attach(**passage(photo, None, note="  The pass rate written on the board. "))

    assert response.status_code == 201
    body = response.json()
    assert (body["state"], body["reason"]) == ("evidence_linked", BY_HAND)
    link = body["evidence"][0]
    assert (link["segment_ordinal"], link["locator"], link["segment_text"], link["note"]) == (
        None,
        None,
        None,
        "The pass rate written on the board.",
    )
    assert (link["locator_kind"], link["stance"], link["attached_by"]) == (
        "none",
        "cited",
        "author",
    )
    assert started.history()[-1] == (
        "evidence_attached",
        "You linked whiteboard-photo.png, the whole file.",
    )


@pytest.mark.parametrize("note", [None, "", "   "])
def test_a_whole_file_link_needs_a_note(
    writer: Browser, runtime: Runtime, note: str | None
) -> None:
    started = Article(writer, runtime, article())
    photo = started.add_source("whiteboard-photo.png", PNG)

    response = started.attach(**passage(photo, None, note=note))

    assert response.status_code == 422
    assert response.json()["field"] == "note"
    assert started.claim()["evidence"] == []


def test_a_note_is_one_to_five_hundred_characters(writer: Browser, runtime: Runtime) -> None:
    started = Article(writer, runtime, article())
    photo = started.add_source("whiteboard-photo.png", PNG)

    assert started.attach(**passage(photo, None, note="n" * 501)).status_code == 422
    assert started.attach(**passage(photo, None, note="n" * 500)).status_code == 201


def test_a_whole_file_cannot_be_quoted(writer: Browser, runtime: Runtime) -> None:
    started = Article(writer, runtime, article())
    photo = started.add_source("whiteboard-photo.png", PNG)

    response = started.attach(**passage(photo, None, note="The board.", quote="6 of 10"))

    assert (response.status_code, response.json()["field"]) == (422, "quote")


def test_a_whole_file_link_keeps_a_resolved_claim_resolved(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime, article())
    photo = started.add_source("whiteboard-photo.png", PNG)
    started.resolve(reason="interpretation")

    started.attach(**passage(photo, None, note="The board."))

    assert started.state() == "resolved"


# ---------------------------------------------------------------- the same passage twice


def test_linking_a_passage_again_answers_with_the_existing_link_and_changes_nothing(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _started(writer, runtime)
    first = started.attach(**passage(notes, 1, quote="6 of 10"))
    started.check(CheckOutcome.EVIDENCE_LINKED)
    events = started.history()

    again = started.attach(**passage(notes, 1, quote="tests passed"))

    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["evidence"] == first.json()["evidence"]
    assert (again.json()["state"], started.history()) == ("evidence_linked", events)


def test_linking_a_whole_file_again_is_the_same_link(writer: Browser, runtime: Runtime) -> None:
    started = Article(writer, runtime, article())
    photo = started.add_source("whiteboard-photo.png", PNG)
    started.attach(**passage(photo, None, note="The board."))

    again = started.attach(**passage(photo, None, note="Another note."))

    assert again.status_code == 200
    assert [link["note"] for link in again.json()["evidence"]] == ["The board."]


def test_different_passages_of_one_source_are_different_links_in_the_order_they_were_made(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    started, notes = _started(writer, runtime)

    started.attach(**passage(notes, 2))
    clock.advance(seconds=1)
    second = started.attach(**passage(notes, 1))

    assert second.status_code == 201
    assert [link["segment_ordinal"] for link in second.json()["evidence"]] == [2, 1]


# ---------------------------------------------------------------- how many


def test_a_claim_holds_ten_links_and_refuses_the_eleventh(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime, article())
    runs = started.add_source("runs.md", MANY)
    for ordinal in range(10):
        assert started.attach(**passage(runs, ordinal)).status_code == 201

    response = started.attach(**passage(runs, 10))

    assert response.status_code == 409
    assert response.json() == {
        "detail": "A claim can hold 10 linked passages. Remove one to add another."
    }
    assert len(started.claim()["evidence"]) == 10
    assert started.attach(**passage(runs, 0)).status_code == 200


def test_the_limit_is_per_claim(writer: Browser, runtime: Runtime) -> None:
    started = Article(writer, runtime, two_claims())
    runs = started.add_source("runs.md", MANY)
    for ordinal in range(10):
        started.attach(**passage(runs, ordinal))

    assert started.attach(OTHER, **passage(runs, 10)).status_code == 201


# ---------------------------------------------------------------- finding the claim


def test_a_claim_of_another_project_is_not_found_when_linking(
    writer: Browser, runtime: Runtime
) -> None:
    _, notes = _started(writer, runtime)
    elsewhere = Article(writer, runtime, article(claim_id=OTHER))

    response = elsewhere.attach(CLAIM, **passage(notes, 1))

    assert (response.status_code, response.json()) == (404, {"detail": "No such claim."})


# ---------------------------------------------------------------- taking a link off


def test_removing_the_link_of_a_checked_claim_asks_for_a_recheck(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _started(writer, runtime)
    link = started.attach(**passage(notes, 1)).json()["evidence"][0]
    started.check(CheckOutcome.EVIDENCE_LINKED)

    response = writer.delete(started.url(CLAIM, "evidence", link["id"]))

    assert response.status_code == 200
    body = response.json()
    assert (body["state"], body["reason"], body["evidence"]) == (
        "needs_rechecking",
        "A linked passage was removed.",
        [],
    )
    assert started.history()[-1] == (
        "evidence_removed",
        "You removed the link to eval-run-notes.md, line 3.",
    )


def test_removing_a_link_from_a_contradicted_claim_asks_for_a_recheck(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _started(writer, runtime)
    link = started.attach(**passage(notes, 1)).json()["evidence"][0]
    started.check(CheckOutcome.CONTRADICTED)

    writer.delete(started.url(CLAIM, "evidence", link["id"]))

    assert started.state() == "needs_rechecking"


@pytest.mark.parametrize("outcome", [CheckOutcome.UNSUPPORTED, CheckOutcome.UNCHECKED])
def test_removing_a_link_does_not_change_a_claim_that_was_not_resting_on_it(
    writer: Browser, runtime: Runtime, outcome: CheckOutcome
) -> None:
    started, notes = _started(writer, runtime)
    link = started.attach(**passage(notes, 1)).json()["evidence"][0]
    started.check(outcome)

    writer.delete(started.url(CLAIM, "evidence", link["id"]))

    assert started.state() == outcome.value
    assert started.history()[-1][0] == "evidence_removed"


def test_removing_a_whole_file_link_says_so(writer: Browser, runtime: Runtime) -> None:
    started = Article(writer, runtime, article())
    photo = started.add_source("whiteboard-photo.png", PNG)
    link = started.attach(**passage(photo, None, note="The board.")).json()["evidence"][0]

    writer.delete(started.url(CLAIM, "evidence", link["id"]))

    assert started.history()[-1] == (
        "evidence_removed",
        "You removed the link to whiteboard-photo.png, the whole file.",
    )
    assert started.state() == "needs_rechecking"


def test_a_link_that_is_not_the_claims_is_not_found(writer: Browser, runtime: Runtime) -> None:
    started = Article(writer, runtime, two_claims())
    notes = started.add_source()
    link = started.attach(OTHER, **passage(notes, 1)).json()["evidence"][0]

    for evidence_id in (link["id"], "no-such-link"):
        response = writer.delete(started.url(CLAIM, "evidence", evidence_id))
        assert (response.status_code, response.json()) == (404, {"detail": "No such evidence."})
    assert len(started.claim(OTHER)["evidence"]) == 1


def test_removing_a_link_leaves_the_source_alone(writer: Browser, runtime: Runtime) -> None:
    started, notes = _started(writer, runtime)
    link = started.attach(**passage(notes, 1)).json()["evidence"][0]

    writer.delete(started.url(CLAIM, "evidence", link["id"]))

    assert writer.get(f"/projects/{started.project_id}/sources/{notes['id']}").status_code == 200


# ---------------------------------------------------------------- words for a place


@pytest.mark.parametrize(
    ("locator", "words"),
    [
        ({"line_start": 14, "line_end": 14}, "line 14"),
        ({"line_start": 14, "line_end": 16}, "lines 14 to 16"),
        ({"page": 9, "paragraph": 2}, "page 9, paragraph 2"),
        ({"page": 9}, "page 9"),
        ({"paragraph": 3}, "paragraph 3"),
        ({"row": 4, "columns": ["suite", "passed"]}, "row 4"),
        ({"row": 0, "columns": ["suite", "passed"]}, "the header row"),
        (None, "the whole file"),
    ],
)
def test_a_place_is_told_in_words(locator: dict[str, Any] | None, words: str) -> None:
    assert locator_in_words(locator) == words


def test_a_pdf_page_is_told_in_the_history(writer: Browser, runtime: Runtime) -> None:
    started = Article(writer, runtime, article())
    report = started.add_source("design-doc.pdf", pdf("Target: p95 latency under 200 ms."))

    started.attach(**passage(report, 0))

    assert started.history()[-1][1] == "You linked design-doc.pdf, page 1, paragraph 1."


def test_a_replaced_file_with_no_change_is_still_linked_by_its_current_revision(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _started(writer, runtime)
    assert (
        replace(
            writer, started.project_id, notes["id"], "eval-run-notes.md", NOTES.encode()
        ).status_code
        == 201
    )
    read_sources(runtime)

    response = started.attach(**{**passage(notes, 1), "revision_ordinal": 2})

    assert response.status_code == 201
    assert response.json()["evidence"][0]["source_revision_ordinal"] == 2
