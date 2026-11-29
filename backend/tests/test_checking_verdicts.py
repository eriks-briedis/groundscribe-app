"""Judging claims: the model proposes, the code verifies what it can."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from checking_helpers import (
    CHECK,
    PASSED,
    PASSED_LINE,
    RERANKER_LINE,
    RERANKER_OFF,
    contradicts,
    supports,
    verdict,
)
from groundscribe.checking.limits import (
    CLAIMS_PER_CALL,
    MAX_PASSAGE_CHARS,
    VERDICT_CHARS_PER_CALL,
)
from groundscribe.checking.retrieval import Subject
from groundscribe.checking.snapshot import ClaimView, Segment
from groundscribe.checking.verdicts import (
    NOT_FACTUAL,
    UNVERIFIED,
    Judged,
    Judgement,
    batches,
    judge,
)
from groundscribe.claims.enums import CheckOutcome, ClaimKind, ClaimState, EvidenceStance
from groundscribe.connections.targets import PreparedModel
from groundscribe.db import TransactionFactory
from llm_helpers import Harness, build_harness


def _segment(ordinal: int, text: str, line: int = 1) -> Segment:
    return Segment(
        "s1", "eval-run-notes.md", 1, ordinal, text, {"line_start": line, "line_end": line}
    )


def _subject(text: str, *candidates: Segment) -> Subject:
    view = ClaimView("claim00001", text, "hash", ClaimState.UNCHECKED, ())
    return Subject(text, view, None, candidates)


PASSED_SEGMENT = _segment(0, PASSED_LINE)
RERANKER_SEGMENT = _segment(2, RERANKER_LINE, line=5)


@pytest.fixture
def harness(transaction: TransactionFactory, tmp_path: Path) -> Harness:
    return build_harness(transaction, tmp_path)


async def _judge(harness: Harness, subjects: list[Subject], *verdicts: dict[str, Any]) -> Judged:
    harness.client.script_response(CHECK, {"verdicts": list(verdicts)})
    return await judge(
        PreparedModel(target=harness.target(), generator=harness.generator),
        harness.operation,
        subjects,
    )


async def _one(harness: Harness, subject: Subject, answer: dict[str, Any]) -> Judgement:
    judged = await _judge(harness, [subject], answer)
    assert judged.unjudged == 0
    (judgement,) = judged.judgements
    return judgement


# ---------------------------------------------------------------- the four verdicts


async def test_a_supported_claim_is_linked_to_the_passage_and_the_words_that_show_it(
    harness: Harness,
) -> None:
    judgement = await _one(harness, _subject(PASSED, PASSED_SEGMENT), supports("C1"))

    assert (judgement.outcome, judgement.kind) == (CheckOutcome.EVIDENCE_LINKED, ClaimKind.FACTUAL)
    assert judgement.reason == "The source reports the same count."
    assert judgement.summary == "Checked: supported by eval-run-notes.md, line 1."
    assert judgement.link is not None
    assert (judgement.link.segment, judgement.link.quote, judgement.link.stance) == (
        PASSED_SEGMENT,
        PASSED,
        EvidenceStance.SUPPORTS,
    )
    assert not judgement.not_factual


async def test_a_contradicted_claim_is_linked_to_the_passage_that_disagrees(
    harness: Harness,
) -> None:
    judgement = await _one(
        harness,
        _subject(RERANKER_OFF, RERANKER_SEGMENT),
        contradicts("C1", quote=RERANKER_LINE),
    )

    assert judgement.outcome is CheckOutcome.CONTRADICTED
    assert judgement.summary == "Checked: contradicted by eval-run-notes.md, line 5."
    assert judgement.link is not None
    assert judgement.link.stance is EvidenceStance.CONTRADICTS


async def test_a_claim_the_passages_do_not_settle_is_unsupported_with_no_link(
    harness: Harness,
) -> None:
    judgement = await _one(harness, _subject("Latency stayed low", PASSED_SEGMENT), verdict("C1"))

    assert judgement.outcome is CheckOutcome.UNSUPPORTED
    assert judgement.reason == "The sources give the pass count but no latency figure."
    assert judgement.summary == "Checked: not supported by the supplied sources."
    assert judgement.link is None


async def test_text_that_is_not_a_factual_claim_is_left_unchecked_with_its_kind(
    harness: Harness,
) -> None:
    judgement = await _one(
        harness,
        _subject("I read that as a decent first result", PASSED_SEGMENT),
        verdict("C1", "interpretation", verdict="not_factual", reason="That is the author's view."),
    )

    assert judgement.outcome is CheckOutcome.UNCHECKED
    assert judgement.not_factual
    assert (judgement.reason, judgement.kind) == (NOT_FACTUAL, ClaimKind.INTERPRETATION)
    assert judgement.reason == (
        "This reads as opinion or interpretation, so it was not checked against the sources."
    )
    assert judgement.summary == "Checked: read as opinion or interpretation."
    assert judgement.link is None


async def test_a_verdict_of_not_factual_that_calls_the_text_factual_has_no_kind(
    harness: Harness,
) -> None:
    judgement = await _one(
        harness,
        _subject(PASSED, PASSED_SEGMENT),
        verdict("C1", "factual", verdict="not_factual"),
    )

    assert judgement.kind is ClaimKind.UNKNOWN


async def test_a_reason_is_one_line_ending_in_a_full_stop(harness: Harness) -> None:
    judgement = await _one(
        harness,
        _subject(PASSED, PASSED_SEGMENT),
        supports("C1", reason="  The source says\n  the  same thing  "),
    )

    assert judgement.reason == "The source says the same thing."


async def test_a_reason_that_is_only_spaces_is_refused_by_the_schema_and_repaired(
    harness: Harness,
) -> None:
    harness.client.script_response(CHECK, {"verdicts": [supports("C1", reason="   ")]})

    judged = await _judge(harness, [_subject(PASSED, PASSED_SEGMENT)], supports("C1"))

    (judgement,) = judged.judgements
    assert judgement.reason == "The source reports the same count."
    assert len(harness.client.received_requests) == 2


# ---------------------------------------------------------------- what the answer may not claim


async def test_a_verdict_for_a_claim_that_was_not_sent_is_dropped_and_one_without_is_unjudged(
    harness: Harness,
) -> None:
    subjects = [_subject(PASSED, PASSED_SEGMENT), _subject(RERANKER_OFF, RERANKER_SEGMENT)]

    judged = await _judge(harness, subjects, supports("C1"), supports("C9"))

    assert [judgement.subject for judgement in judged.judgements] == [subjects[0]]
    assert judged.unjudged == 1


async def test_the_first_verdict_for_a_claim_is_the_one_that_counts(harness: Harness) -> None:
    judged = await _judge(
        harness, [_subject(PASSED, PASSED_SEGMENT)], verdict("C1"), supports("C1")
    )

    assert [j.outcome for j in judged.judgements] == [CheckOutcome.UNSUPPORTED]
    assert judged.unjudged == 0


@pytest.mark.parametrize(
    "answer",
    [
        supports("C1", passage="P9"),
        supports("C1", passage="P2"),
        supports("C1", passage=None),
        supports("C1", quote="6 of 10 tests failed"),
        supports("C1", quote="6 of 10 TESTS PASSED"),
        supports("C1", quote=None),
        supports("C1", quote="   "),
        contradicts("C1", passage="P2"),
        contradicts("C1", quote="no such words"),
    ],
)
async def test_a_passage_that_is_not_one_of_the_claims_or_a_quote_it_does_not_hold_is_not_linked(
    harness: Harness, answer: dict[str, Any]
) -> None:
    # P2 belongs to the second claim, and is no passage of the first.
    subjects = [_subject(PASSED, PASSED_SEGMENT), _subject("Anything else", RERANKER_SEGMENT)]

    judged = await _judge(harness, subjects, answer)

    (judgement,) = judged.judgements
    assert (judgement.outcome, judgement.reason, judgement.link) == (
        CheckOutcome.UNSUPPORTED,
        "The model pointed to a passage that could not be verified, so no link was made.",
        None,
    )
    assert judgement.reason == UNVERIFIED
    assert judgement.summary == "Checked: not supported by the supplied sources."


async def test_a_quote_is_found_after_whitespace_is_collapsed(harness: Harness) -> None:
    passage = _segment(0, "Suite:  retrieval-v2.\n6 of 10\ttests passed.")

    judgement = await _one(
        harness,
        _subject(PASSED, passage),
        supports("C1", quote="retrieval-v2. 6 of 10 tests passed"),
    )

    assert judgement.outcome is CheckOutcome.EVIDENCE_LINKED
    assert judgement.link is not None
    assert judgement.link.quote == "retrieval-v2. 6 of 10 tests passed"


# ---------------------------------------------------------------- the figure cross-check


@pytest.mark.parametrize(
    ("claim", "text", "quote", "outcome", "reason"),
    [
        (
            PASSED,
            PASSED_LINE,
            PASSED,
            CheckOutcome.EVIDENCE_LINKED,
            "The source reports the same count.",
        ),
        (
            "9 of 10 tests passed",
            PASSED_LINE,
            PASSED,
            CheckOutcome.UNSUPPORTED,
            "The linked passage does not contain the figure 9.",
        ),
        (
            "6 of 12 tests passed",
            PASSED_LINE,
            PASSED,
            CheckOutcome.UNSUPPORTED,
            "The linked passage does not contain the figure 12.",
        ),
        (
            "1,200 users signed up",
            "Signed up: 1200 users",
            "1200 users",
            CheckOutcome.EVIDENCE_LINKED,
            None,
        ),
        (
            "1,300 users signed up",
            "Signed up: 1200 users",
            "1200 users",
            CheckOutcome.UNSUPPORTED,
            "The linked passage does not contain the figure 1,300.",
        ),
        (
            "95% of runs passed",
            "95% of runs passed",
            "95% of runs",
            CheckOutcome.EVIDENCE_LINKED,
            None,
        ),
        (
            "96% of runs passed",
            "95% of runs passed",
            "95% of runs",
            CheckOutcome.UNSUPPORTED,
            "The linked passage does not contain the figure 96%.",
        ),
        ("It took 3.50 s", "It took 3.5 s", "took 3.5 s", CheckOutcome.EVIDENCE_LINKED, None),
        (
            "It took 3.6 s",
            "It took 3.5 s",
            "took 3.5 s",
            CheckOutcome.UNSUPPORTED,
            "The linked passage does not contain the figure 3.6.",
        ),
        (
            "Q3 failed in retrieval-v2",
            "Failed: Q3 in retrieval-v2",
            "Q3 in retrieval-v2",
            CheckOutcome.EVIDENCE_LINKED,
            None,
        ),
    ],
)
async def test_a_claim_is_supported_only_if_the_passage_it_quotes_has_every_figure_of_it(
    harness: Harness,
    claim: str,
    text: str,
    quote: str,
    outcome: CheckOutcome,
    reason: str | None,
) -> None:
    judgement = await _one(harness, _subject(claim, _segment(0, text)), supports("C1", quote=quote))

    assert judgement.outcome is outcome
    if outcome is CheckOutcome.UNSUPPORTED:
        assert (judgement.reason, judgement.link) == (reason, None)
        assert judgement.summary == "Checked: not supported by the supplied sources."
    else:
        assert judgement.link is not None


async def test_the_figures_are_looked_for_in_the_whole_passage_not_only_the_quote(
    harness: Harness,
) -> None:
    judgement = await _one(
        harness, _subject(PASSED, PASSED_SEGMENT), supports("C1", quote="tests passed")
    )

    assert judgement.outcome is CheckOutcome.EVIDENCE_LINKED


async def test_a_contradiction_is_not_held_to_the_figures_of_the_claim(harness: Harness) -> None:
    judgement = await _one(
        harness,
        _subject("9 of 10 tests passed", PASSED_SEGMENT),
        contradicts("C1"),
    )

    assert judgement.outcome is CheckOutcome.CONTRADICTED


# ---------------------------------------------------------------- what is sent, and how much


def test_claims_are_sent_at_most_six_at_a_time() -> None:
    subjects = [_subject(f"Claim {number}", PASSED_SEGMENT) for number in range(7)]

    assert [len(group) for group in batches(subjects)] == [CLAIMS_PER_CALL, 1]


def test_claims_are_sent_with_at_most_twelve_thousand_characters_of_passages() -> None:
    long = _segment(0, "word " * 1000)
    subjects = [_subject(f"Claim {number}", long, long, long) for number in range(5)]

    assert [len(group) for group in batches(subjects)] == [2, 2, 1]
    assert 3 * MAX_PASSAGE_CHARS * 2 == VERDICT_CHARS_PER_CALL


def test_a_claim_with_more_passages_than_a_call_may_carry_keeps_the_first_that_fit() -> None:
    long = _segment(0, "word " * 1000)

    (group,) = batches([_subject("Claim", *(long,) * 8)])

    assert [len(subject.candidates) for subject in group] == [6]


async def test_the_model_sees_each_claim_with_its_passages_labelled_once_across_the_call(
    harness: Harness,
) -> None:
    subjects = [
        _subject(PASSED, PASSED_SEGMENT, RERANKER_SEGMENT),
        _subject(RERANKER_OFF, RERANKER_SEGMENT),
    ]

    await _judge(harness, subjects, supports("C1"), verdict("C2"))

    request = harness.client.last_request
    assert request is not None
    prompt = request.user_text()
    assert f"Claim C1: {PASSED}\n" in prompt
    assert f"Claim C2: {RERANKER_OFF}\n" in prompt
    assert f"[P1] eval-run-notes.md, line 1\n{PASSED_LINE}\n" in prompt
    assert f"[P2] eval-run-notes.md, line 5\n{RERANKER_LINE}\n" in prompt
    assert f"[P3] eval-run-notes.md, line 5\n{RERANKER_LINE}\n" in prompt
    for rule in ("ONLY the passages", "no outside knowledge", "supported", "contradicted"):
        assert rule in prompt
    for rule in ("not_supported", "not_factual", "EXACTLY", "Never say that the claim is false"):
        assert rule in prompt


async def test_a_passage_over_the_limit_is_cut_and_the_model_is_told(harness: Harness) -> None:
    long = _segment(0, "a" * MAX_PASSAGE_CHARS + "TAIL")

    await _judge(harness, [_subject(PASSED, long)], verdict("C1"))

    request = harness.client.last_request
    assert request is not None
    prompt = request.user_text()
    assert "a" * MAX_PASSAGE_CHARS in prompt
    assert "TAIL" not in prompt
    assert "The passage continues beyond this point." in prompt
