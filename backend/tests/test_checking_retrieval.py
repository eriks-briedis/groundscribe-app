"""Which passages each claim is judged against: linked ones first, then the best matches."""

from __future__ import annotations

import pytest

from account_helpers import Browser
from checking_helpers import (
    EVAL_NOTES,
    PASSED,
    PASSED_LINE,
    RERANKER_LINE,
    add_source,
    replace_source,
    started,
)
from claim_helpers import CLAIM, article, passage
from groundscribe.app.runtime import Runtime
from groundscribe.checking.limits import CANDIDATES_PER_CLAIM, MAX_CANDIDATES
from groundscribe.checking.retrieval import retrieve
from groundscribe.checking.snapshot import ClaimView, Segment, Snapshot, take_snapshot
from groundscribe.checking.verdicts import NO_PASSAGE, no_passage
from groundscribe.claims.enums import CheckOutcome, ClaimState
from groundscribe.llm.fake import FakeLLMClient
from groundscribe.sources import search as searching
from project_helpers import create_project
from source_helpers import source


def _segment(ordinal: int, text: str, source_id: str = "s1", revision: int = 1) -> Segment:
    return Segment(source_id, "notes.md", revision, ordinal, text, {"line_start": 1, "line_end": 1})


def _claim(text: str, *linked: Segment) -> ClaimView:
    return ClaimView("claim00001", text, "hash", ClaimState.UNCHECKED, tuple(linked))


def test_the_best_matches_for_the_claims_words_are_its_candidates_best_first() -> None:
    segments = [
        _segment(0, "Lunch was late."),
        _segment(1, f"Suite: retrieval-v2. {PASSED}."),
        _segment(2, "Only 6 of the cakes were eaten."),
    ]

    (subject,) = retrieve([_claim(PASSED)], [], segments)

    assert [segment.ordinal for segment in subject.candidates] == [1, 2]


def test_the_words_of_the_sources_are_counted_once_for_all_the_claims_of_a_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    counted: list[str] = []
    real = searching._words

    def counting(text: str) -> list[str]:
        counted.append(text)
        return real(text)

    monkeypatch.setattr(searching, "_words", counting)
    segments = [_segment(number, f"Run {number}: {PASSED}.") for number in range(30)]
    claims = [_claim(f"Run {number}: {PASSED}") for number in range(20)]

    retrieve(claims, [], segments)

    # Each passage once and each claim once; ranking afresh for every claim counted
    # the 30 passages 20 times over.
    assert len(counted) == 30 + 20


def test_no_more_than_five_matches_are_taken() -> None:
    segments = [_segment(number, f"Run {number}: {PASSED}.") for number in range(20)]

    (subject,) = retrieve([_claim(PASSED)], [], segments)

    assert len(subject.candidates) == CANDIDATES_PER_CLAIM == 5


def test_a_passage_already_linked_is_always_a_candidate_whatever_it_says() -> None:
    linked = _segment(7, "Weather: dry.")
    segments = [linked, _segment(1, f"Suite: {PASSED}.")]

    (subject,) = retrieve([_claim(PASSED, linked)], [], segments)

    assert [segment.ordinal for segment in subject.candidates] == [7, 1]


def test_a_passage_that_is_linked_and_also_matches_is_one_candidate() -> None:
    match = _segment(1, f"Suite: {PASSED}.")

    (subject,) = retrieve([_claim(PASSED, match)], [], [match])

    assert subject.candidates == (match,)


def test_a_linked_passage_of_a_source_no_longer_searched_is_still_a_candidate() -> None:
    gone = _segment(3, "Old notes.", source_id="s2")

    (subject,) = retrieve([_claim(PASSED, gone)], [], [])

    assert subject.candidates == (gone,)


def test_a_claim_is_judged_against_at_most_eight_passages_the_linked_ones_first() -> None:
    linked = [_segment(number, "Other: dry.") for number in range(100, 106)]
    segments = [_segment(number, f"Run {number}: {PASSED}.") for number in range(20)]

    (subject,) = retrieve([_claim(PASSED, *linked)], [], segments)

    assert len(subject.candidates) == MAX_CANDIDATES == 8
    assert [segment.ordinal for segment in subject.candidates[:6]] == list(range(100, 106))


def test_a_claim_nothing_in_the_sources_mentions_has_no_candidates_and_is_unsupported() -> None:
    (subject,) = retrieve([_claim("Quarterly revenue doubled")], [], [_segment(0, PASSED)])

    judgement = no_passage(subject)

    assert subject.candidates == ()
    assert (judgement.outcome, judgement.reason) == (
        CheckOutcome.UNSUPPORTED,
        "No passage in the supplied sources mentions this.",
    )
    assert judgement.reason == NO_PASSAGE
    assert judgement.link is None


# ---------------------------------------------------------------- what the snapshot offers


def _snapshot(runtime: Runtime, writer: Browser, article_id: str) -> Snapshot | None:
    user = writer.user()
    assert user is not None
    with runtime.read_transaction() as session:
        return take_snapshot(session, runtime, user_id=user["id"], article_id=article_id)


async def test_the_snapshot_holds_the_claims_the_sources_and_the_revision_it_read(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    draft = await add_source(run, "old-draft.md", b"6 of 10 tests passed in an old draft.\n")
    assert (
        writer.patch(
            f"/projects/{run.project_id}/sources/{draft['id']}", json={"role": "draft"}
        ).status_code
        == 200
    )

    snapshot = _snapshot(check_runtime, writer, run.id)

    assert snapshot is not None
    assert snapshot.revision_ordinal == 1
    assert [(claim.id, claim.text, claim.state) for claim in snapshot.claims] == [
        (CLAIM, PASSED, ClaimState.UNCHECKED)
    ]
    assert [(s.source_name, s.ordinal, s.text) for s in snapshot.segments] == [
        ("eval-run-notes.md", 0, PASSED_LINE),
        ("eval-run-notes.md", 1, "Failed: Q3, Q5, Q8, Q9. All four are multi-hop."),
        ("eval-run-notes.md", 2, RERANKER_LINE),
    ]
    assert snapshot.checked_by == "example-model via My endpoint"
    assert snapshot.pending == ()


async def test_a_linked_passage_is_offered_until_its_source_changes_under_it(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    (notes,) = writer.get(f"/projects/{run.project_id}/sources").json()
    found = source(writer, run.project_id, notes["id"])
    assert run.attach(CLAIM, **passage(found, 0)).status_code == 201

    before = _snapshot(check_runtime, writer, run.id)
    assert before is not None
    assert [s.text for s in before.claims[0].linked] == [PASSED_LINE]

    await replace_source(run, found, EVAL_NOTES.replace("6 of 10", "7 of 10").encode())

    after = _snapshot(check_runtime, writer, run.id)
    assert after is not None
    assert after.claims[0].linked == ()


def test_a_snapshot_is_nothing_for_an_article_that_is_not_the_users(
    writer: Browser, writer2: Browser, check_runtime: Runtime
) -> None:
    project = create_project(writer)
    user = writer2.user()
    assert user is not None

    with check_runtime.read_transaction() as session:
        assert (
            take_snapshot(
                session, check_runtime, user_id=user["id"], article_id=project["article"]["id"]
            )
            is None
        )
        assert take_snapshot(session, check_runtime, user_id=user["id"], article_id=None) is None
