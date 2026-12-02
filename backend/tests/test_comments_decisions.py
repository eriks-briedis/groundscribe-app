"""The writer's decisions about proposed edits: what each does, what each refuses, all or none."""

from __future__ import annotations

from typing import Any

import pytest

from account_helpers import Browser, SteppedClock
from claim_helpers import Article
from editing_helpers import (
    FIRST,
    SECOND,
    comment_status,
    comment_url,
    decide,
    listing,
    marked,
    proposal_rows,
    propose,
    put,
)
from groundscribe.app.runtime import Runtime
from groundscribe.comments.enums import CommentStatus, ProposalStatus
from groundscribe.comments.limits import MAX_DECISIONS
from groundscribe.comments.proposals import STALE_ERROR

P1 = "proposal0001"
P2 = "proposal0002"


def _article(writer: Browser, runtime: Runtime, *, beside: Article | None = None) -> Article:
    run = Article(writer, runtime, marked(FIRST, SECOND), beside=beside)
    put(run, FIRST)
    put(run, SECOND, "Say it plainly.")
    return run


def _states(run: Article, comment_id: str = FIRST) -> tuple[str, str | None]:
    found = comment_status(run, comment_id)
    return found["status"], found["error"]


def _proposal(run: Article, proposal_id: str = P1) -> dict[str, Any]:
    (found,) = [item for item in listing(run)["proposals"] if item["id"] == proposal_id]
    return dict(found)


# ---------------------------------------------------------------- accepted


def test_accepting_a_waiting_edit_applies_its_comments_and_answers_the_comment_list(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    run = _article(writer, runtime)
    propose(runtime, run, FIRST, SECOND)
    clock.advance(seconds=5)

    response = decide(run, (P1, "accepted"))

    assert response.status_code == 200
    assert response.json() == listing(run)
    assert (_states(run, FIRST), _states(run, SECOND)) == (("applied", None), ("applied", None))
    shown = _proposal(run)
    assert (shown["status"], shown["decided_at"]) == ("accepted", "2026-03-04T12:00:05Z")


def test_accepting_a_suggestion_for_text_elsewhere_leaves_the_comments_alone(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    propose(runtime, run, FIRST, in_scope=False, comment_status=None)

    decide(run, (P1, "accepted"))

    assert _proposal(run)["status"] == "accepted"
    assert _states(run) == ("pending", None)


@pytest.mark.parametrize(
    "status", [ProposalStatus.ACCEPTED, ProposalStatus.STALE, ProposalStatus.REJECTED]
)
def test_only_a_waiting_edit_can_be_accepted(
    writer: Browser, runtime: Runtime, status: ProposalStatus
) -> None:
    run = _article(writer, runtime)
    propose(runtime, run, FIRST, status=status)

    response = decide(run, (P1, "accepted"))

    assert (response.status_code, response.json()) == (
        409,
        {"detail": "Only an edit that is waiting for a decision can be accepted."},
    )
    assert proposal_rows(runtime) == {P1: status}


# ---------------------------------------------------------------- rejected


def test_rejecting_a_waiting_edit_sends_its_comments_back_to_waiting(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    propose(runtime, run, FIRST, SECOND)

    response = decide(run, (P1, "rejected"))

    assert response.status_code == 200
    assert response.json()["proposals"] == []
    assert (_states(run, FIRST), _states(run, SECOND)) == (("pending", None), ("pending", None))
    assert proposal_rows(runtime) == {P1: ProposalStatus.REJECTED}


def test_rejecting_an_out_of_date_edit_keeps_what_the_comments_were_told(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    propose(runtime, run, FIRST)
    decide(run, (P1, "stale"))

    decide(run, (P1, "rejected"))

    assert _states(run) == ("pending", STALE_ERROR)
    assert proposal_rows(runtime) == {P1: ProposalStatus.REJECTED}


def test_rejecting_an_edit_leaves_a_comment_another_edit_still_answers_as_it_is(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    propose(
        runtime,
        run,
        FIRST,
        proposal_id=P1,
        status=ProposalStatus.ACCEPTED,
        comment_status=CommentStatus.APPLIED,
    )
    propose(runtime, run, FIRST, proposal_id=P2, comment_status=None)

    decide(run, (P2, "rejected"))

    assert _states(run) == ("applied", None)


def test_rejecting_an_edit_for_text_elsewhere_leaves_the_comments_alone(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    propose(runtime, run, FIRST, proposal_id=P1)
    propose(runtime, run, FIRST, proposal_id=P2, in_scope=False, comment_status=None)

    decide(run, (P2, "rejected"))

    assert _states(run) == ("proposed", None)
    assert proposal_rows(runtime) == {P1: ProposalStatus.PENDING, P2: ProposalStatus.REJECTED}


@pytest.mark.parametrize("status", [ProposalStatus.ACCEPTED, ProposalStatus.REJECTED])
def test_an_accepted_or_rejected_edit_cannot_be_rejected(
    writer: Browser, runtime: Runtime, status: ProposalStatus
) -> None:
    run = _article(writer, runtime)
    propose(runtime, run, FIRST, status=status)

    response = decide(run, (P1, "rejected"))

    assert (response.status_code, response.json()) == (
        409,
        {"detail": "Only an edit that is waiting or out of date can be rejected."},
    )


# ---------------------------------------------------------------- undone


def test_undoing_an_accepted_edit_makes_it_wait_again_with_its_comments(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    propose(runtime, run, FIRST, SECOND)
    decide(run, (P1, "accepted"))

    response = decide(run, (P1, "undone"))

    assert response.status_code == 200
    shown = _proposal(run)
    assert (shown["status"], shown["decided_at"]) == ("pending", None)
    assert (_states(run, FIRST), _states(run, SECOND)) == (("proposed", None), ("proposed", None))


def test_undoing_an_accepted_suggestion_leaves_the_comments_alone(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    propose(runtime, run, FIRST, in_scope=False, comment_status=None)
    decide(run, (P1, "accepted"))

    decide(run, (P1, "undone"))

    assert (_proposal(run)["status"], _states(run)) == ("pending", ("pending", None))


@pytest.mark.parametrize(
    "status", [ProposalStatus.PENDING, ProposalStatus.STALE, ProposalStatus.REJECTED]
)
def test_only_an_accepted_edit_can_be_undone(
    writer: Browser, runtime: Runtime, status: ProposalStatus
) -> None:
    run = _article(writer, runtime)
    propose(runtime, run, FIRST, status=status)

    response = decide(run, (P1, "undone"))

    assert (response.status_code, response.json()) == (
        409,
        {"detail": "Only an accepted edit can be undone."},
    )


# ---------------------------------------------------------------- stale


def test_an_edit_the_app_could_not_place_goes_out_of_date_and_its_comments_say_so(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    propose(runtime, run, FIRST, SECOND)

    response = decide(run, (P1, "stale"))

    assert response.status_code == 200
    assert _proposal(run)["status"] == "stale"
    assert (_states(run, FIRST), _states(run, SECOND)) == (
        (
            "pending",
            "The text changed while this edit was being written. Fix it again on the current text.",
        ),
        ("pending", STALE_ERROR),
    )


def test_a_suggestion_that_cannot_be_placed_goes_out_of_date_without_touching_the_comments(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    propose(runtime, run, FIRST, in_scope=False, comment_status=None)

    decide(run, (P1, "stale"))

    assert (_proposal(run)["status"], _states(run)) == ("stale", ("pending", None))


@pytest.mark.parametrize(
    "status", [ProposalStatus.ACCEPTED, ProposalStatus.STALE, ProposalStatus.REJECTED]
)
def test_only_a_waiting_edit_can_go_out_of_date(
    writer: Browser, runtime: Runtime, status: ProposalStatus
) -> None:
    run = _article(writer, runtime)
    propose(runtime, run, FIRST, status=status)

    response = decide(run, (P1, "stale"))

    assert (response.status_code, response.json()) == (
        409,
        {"detail": "Only an edit that is waiting for a decision can be marked out of date."},
    )


# ---------------------------------------------------------------- all or none


def test_one_decision_that_is_not_allowed_refuses_the_whole_request(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    propose(runtime, run, FIRST, proposal_id=P1)
    propose(runtime, run, SECOND, proposal_id=P2, status=ProposalStatus.REJECTED)

    response = decide(run, (P1, "accepted"), (P2, "accepted"))

    assert response.status_code == 409
    assert proposal_rows(runtime) == {P1: ProposalStatus.PENDING, P2: ProposalStatus.REJECTED}
    assert _states(run) == ("proposed", None)


def test_an_edit_that_is_not_there_refuses_the_whole_request_with_a_sentence(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    propose(runtime, run, FIRST)

    response = decide(run, (P1, "accepted"), ("no-such-edit", "rejected"))

    assert (response.status_code, response.json()) == (404, {"detail": "No such edit."})
    assert proposal_rows(runtime) == {P1: ProposalStatus.PENDING}


def test_an_edit_of_another_article_is_not_found(writer: Browser, runtime: Runtime) -> None:
    run = _article(writer, runtime)
    other = _article(writer, runtime, beside=run)
    propose(runtime, other, FIRST)

    response = decide(run, (P1, "rejected"))

    assert (response.status_code, response.json()) == (404, {"detail": "No such edit."})
    assert proposal_rows(runtime) == {P1: ProposalStatus.PENDING}


def test_decisions_are_made_in_order_so_an_edit_can_be_accepted_and_taken_back_at_once(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    propose(runtime, run, FIRST)

    response = decide(run, (P1, "accepted"), (P1, "undone"))

    assert response.status_code == 200
    assert proposal_rows(runtime) == {P1: ProposalStatus.PENDING}
    assert _states(run) == ("proposed", None)


def test_deciding_twice_the_same_thing_in_one_request_is_refused_whole(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    propose(runtime, run, FIRST)

    response = decide(run, (P1, "accepted"), (P1, "accepted"))

    assert response.status_code == 409
    assert proposal_rows(runtime) == {P1: ProposalStatus.PENDING}


# ---------------------------------------------------------------- the request


def test_between_one_and_a_hundred_decisions_are_taken(writer: Browser, runtime: Runtime) -> None:
    run = _article(writer, runtime)
    url = comment_url(run, "proposals", "decisions")

    empty = writer.post(url, json={"decisions": []})
    many = writer.post(
        url,
        json={"decisions": [{"proposal_id": "x", "decision": "accepted"}] * (MAX_DECISIONS + 1)},
    )

    assert (empty.status_code, many.status_code) == (422, 422)


def test_a_decision_must_be_one_of_the_four(writer: Browser, runtime: Runtime) -> None:
    run = _article(writer, runtime)

    response = writer.post(
        comment_url(run, "proposals", "decisions"),
        json={"decisions": [{"proposal_id": P1, "decision": "approved"}]},
    )

    assert response.status_code == 422
