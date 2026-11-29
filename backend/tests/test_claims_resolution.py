"""The writer keeps a sentence as written, and changes their mind."""

from __future__ import annotations

import pytest

from account_helpers import Browser, SteppedClock
from claim_helpers import CLAIM, PASSED, Article, article, passage
from groundscribe.app.runtime import Runtime
from groundscribe.claims.enums import CheckOutcome
from groundscribe.claims.hashing import claim_hash
from groundscribe.claims.models import Claim

SENTENCES = {
    "source_wrong": "You kept this as written: the source is wrong or out of date.",
    "evidence_elsewhere": (
        "You kept this as written: you have evidence that cannot be added as a source."
    ),
    "interpretation": "You kept this as written: it is your interpretation, not a factual claim.",
    "other": "You kept this as written.",
}


def _contradicted(writer: Browser, runtime: Runtime) -> Article:
    started = Article(writer, runtime, article())
    started.check(CheckOutcome.CONTRADICTED, reason="The source reports 6 of 10.")
    return started


# ---------------------------------------------------------------- resolving


@pytest.mark.parametrize("reason", list(SENTENCES))
def test_each_reason_resolves_the_claim_and_says_so_in_one_sentence(
    writer: Browser, runtime: Runtime, reason: str
) -> None:
    started = _contradicted(writer, runtime)

    response = started.resolve(reason=reason, note="The run used the old index.")

    assert response.status_code == 200
    body = response.json()
    assert (body["state"], body["reason"]) == ("resolved", SENTENCES[reason])
    assert body["resolution"]["reason"] == reason
    assert body["resolution"]["note"] == "The run used the old index."
    assert started.history()[-1] == (
        "resolved",
        f"{SENTENCES[reason]} Your note: The run used the old index.",
    )


def test_a_resolution_is_stamped_with_when_it_was_made_and_the_words_it_was_made_for(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    started = _contradicted(writer, runtime)
    clock.advance(hours=2)

    body = started.resolve(reason="source_wrong").json()

    assert set(body["resolution"]) == {"reason", "note", "resolved_at"}
    assert body["resolution"]["resolved_at"] == "2026-03-04T14:00:00Z"
    with runtime.read_transaction() as session:
        row = session.get_one(Claim, CLAIM)
        assert row.resolved_text_hash == claim_hash(PASSED)


def test_a_resolution_without_a_note_has_none_in_the_history_line_either(
    writer: Browser, runtime: Runtime
) -> None:
    started = _contradicted(writer, runtime)

    body = started.resolve(reason="source_wrong", note="   ").json()

    assert body["resolution"]["note"] is None
    assert started.history()[-1] == ("resolved", SENTENCES["source_wrong"])


@pytest.mark.parametrize("note", [None, "", "  "])
def test_the_reason_other_needs_a_note(writer: Browser, runtime: Runtime, note: str | None) -> None:
    started = _contradicted(writer, runtime)

    response = started.resolve(reason="other", note=note)

    assert response.status_code == 422
    assert response.json() == {"detail": "Say why the sentence stays.", "field": "note"}
    assert started.state() == "contradicted"


def test_a_note_is_at_most_a_thousand_characters(writer: Browser, runtime: Runtime) -> None:
    started = _contradicted(writer, runtime)

    refused = started.resolve(reason="source_wrong", note="n" * 1001)

    assert (refused.status_code, refused.json()["field"]) == (422, "note")
    assert started.resolve(reason="source_wrong", note="n" * 1000).status_code == 200


def test_an_unknown_reason_is_refused(writer: Browser, runtime: Runtime) -> None:
    started = _contradicted(writer, runtime)

    assert started.resolve(reason="because").status_code == 422


@pytest.mark.parametrize(
    "outcome",
    [CheckOutcome.UNSUPPORTED, CheckOutcome.CONTRADICTED, CheckOutcome.UNCHECKED],
)
def test_a_finding_or_an_unchecked_claim_can_be_resolved(
    writer: Browser, runtime: Runtime, outcome: CheckOutcome
) -> None:
    started = Article(writer, runtime, article())
    started.check(outcome)

    assert started.resolve(reason="interpretation").status_code == 200


def test_a_claim_waiting_for_a_recheck_can_be_resolved(writer: Browser, runtime: Runtime) -> None:
    started = Article(writer, runtime, article())
    started.check(CheckOutcome.EVIDENCE_LINKED)
    started.save(article("9 of 10 tests passed"))

    assert started.resolve(reason="interpretation").status_code == 200


def test_a_claim_nobody_has_checked_can_be_resolved(writer: Browser, runtime: Runtime) -> None:
    started = Article(writer, runtime, article())

    assert started.resolve(reason="evidence_elsewhere").status_code == 200


def test_a_claim_with_linked_evidence_or_already_resolved_has_nothing_to_resolve(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime, article())
    started.check(CheckOutcome.EVIDENCE_LINKED)

    linked = started.resolve(reason="source_wrong")

    assert (linked.status_code, linked.json()) == (
        409,
        {"detail": "Only a finding that is open can be resolved."},
    )
    started.check(CheckOutcome.UNSUPPORTED)
    assert started.resolve(reason="source_wrong").status_code == 200
    assert started.resolve(reason="source_wrong").status_code == 409
    assert started.history().count(("resolved", SENTENCES["source_wrong"])) == 1


def test_resolving_keeps_the_links_and_the_last_check(writer: Browser, runtime: Runtime) -> None:
    started = Article(writer, runtime, article())
    notes = started.add_source()
    started.attach(**passage(notes, 1))
    started.check(CheckOutcome.CONTRADICTED, reason="The source reports 6 of 10.")

    body = started.resolve(reason="source_wrong").json()

    assert len(body["evidence"]) == 1
    assert (body["checked_by"], body["checked_revision_ordinal"]) == (
        "example-model via My model",
        1,
    )


def test_a_claim_of_another_project_is_not_found_when_resolving(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime, article())
    elsewhere = Article(writer, runtime)

    response = elsewhere.resolve(CLAIM, reason="source_wrong")

    assert (response.status_code, response.json()) == (404, {"detail": "No such claim."})
    assert started.state() == "unchecked"


# ---------------------------------------------------------------- reopening


def test_reopening_a_resolved_claim_asks_for_a_check_and_forgets_the_resolution(
    writer: Browser, runtime: Runtime
) -> None:
    started = _contradicted(writer, runtime)
    started.resolve(reason="source_wrong", note="The run used the old index.")

    response = writer.post(started.url(CLAIM, "reopen"))

    assert response.status_code == 200
    body = response.json()
    assert (body["state"], body["reason"], body["resolution"]) == (
        "needs_rechecking",
        "Reopened by you.",
        None,
    )
    with runtime.read_transaction() as session:
        row = session.get_one(Claim, CLAIM)
        assert (row.resolved_reason, row.resolved_note, row.resolved_at) == (None, None, None)
    assert started.history()[-1][0] == "reopened"


@pytest.mark.parametrize("outcome", [None, CheckOutcome.UNSUPPORTED, CheckOutcome.EVIDENCE_LINKED])
def test_a_claim_that_is_not_resolved_cannot_be_reopened(
    writer: Browser, runtime: Runtime, outcome: CheckOutcome | None
) -> None:
    started = Article(writer, runtime, article())
    if outcome is not None:
        started.check(outcome)

    response = writer.post(started.url(CLAIM, "reopen"))

    assert response.status_code == 409
    assert response.json() == {
        "detail": "This claim has not been resolved, so there is nothing to reopen."
    }


def test_the_whole_story_of_a_resolution_stays_in_the_history(
    writer: Browser, runtime: Runtime
) -> None:
    started = _contradicted(writer, runtime)
    started.resolve(reason="source_wrong")
    writer.post(started.url(CLAIM, "reopen"))
    started.resolve(reason="interpretation", note="My reading.")

    assert [kind for kind, _ in started.history()] == [
        "created",
        "checked",
        "resolved",
        "reopened",
        "resolved",
    ]


# ---------------------------------------------------------------- what saving does not do


def test_saving_does_not_dismiss_a_finding_and_a_finding_does_not_block_saving(
    writer: Browser, runtime: Runtime
) -> None:
    started = _contradicted(writer, runtime)

    started.save(article(), checkpoint=True)
    started.save(
        {**article(), "content": [*article()["content"], {"type": "horizontalRule"}]},
        checkpoint=True,
    )

    assert started.state() == "contradicted"
    assert started.claims()["counts"]["contradicted"] == 1


def test_saving_does_not_undo_a_resolution(writer: Browser, runtime: Runtime) -> None:
    started = _contradicted(writer, runtime)
    started.resolve(reason="source_wrong")

    started.save(article(), checkpoint=True)

    assert started.state() == "resolved"
