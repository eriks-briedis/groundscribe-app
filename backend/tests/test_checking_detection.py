"""Finding assertions: what is sent to the model, and what of its answer is believed."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from checking_helpers import DETECT, PASSED, detected
from document_helpers import block_id, claimed, doc, heading, paragraph, table
from groundscribe.checking.detection import (
    Detection,
    batches,
    blocks_to_scan,
    covered_ranges,
    detect_claims,
)
from groundscribe.checking.limits import (
    DETECT_BLOCKS_PER_CALL,
    DETECT_CHARS_PER_CALL,
    MAX_NEW_CLAIMS_PER_CHECK,
)
from groundscribe.claims.hashing import claim_hash
from groundscribe.claims.models import PendingAnchor
from groundscribe.connections.targets import PreparedModel
from groundscribe.db import TransactionFactory
from groundscribe.document import Block
from groundscribe.document.utf16 import utf16_slice
from llm_helpers import Harness, build_harness


def _block(number: int, text: str, kind: str = "paragraph") -> Block:
    return Block(id=block_id(number), type=kind, text=text, depth=0)


def _code_block(number: int, text: str) -> dict[str, Any]:
    return {
        "type": "codeBlock",
        "attrs": {"id": block_id(number), "language": None},
        "content": [{"type": "text", "text": text}],
    }


@pytest.fixture
def harness(transaction: TransactionFactory, tmp_path: Path) -> Harness:
    return build_harness(transaction, tmp_path)


async def _detect(
    harness: Harness,
    scanned: list[Block],
    *answers: dict[str, Any],
    covered: dict[str, list[tuple[int, int]]] | None = None,
    declined: frozenset[str] = frozenset(),
    stop: bool = False,
) -> Detection:
    for answer in answers:
        harness.client.script_response(DETECT, answer)
    return await detect_claims(
        PreparedModel(target=harness.target(), generator=harness.generator),
        harness.operation,
        scanned,
        covered or {},
        declined=declined,
        cancelled=lambda: stop,
    )


# ---------------------------------------------------------------- what is sent


def test_code_blocks_and_blocks_with_fewer_than_four_words_are_not_sent() -> None:
    document = doc(
        heading(1, "Notes on a failed retrieval eval"),
        paragraph(2, "Only three words"),
        _code_block(3, "print('six of ten tests passed today')"),
        paragraph(4, f"We reran it and {PASSED}."),
    )

    sent = blocks_to_scan(document, {})

    assert [block.id for block in sent] == [block_id(1), block_id(4)]


def test_the_cells_of_a_table_are_not_sent_however_many_words_they_have() -> None:
    document = doc(
        paragraph(1, f"We reran it and {PASSED}."),
        table(1, ["Suite", "Notes"], ["retrieval-v2", f"We reran it and {PASSED} again."]),
        paragraph(2, f"Then we ran it again and {PASSED}."),
    )

    sent = blocks_to_scan(document, {})

    assert [block.id for block in sent] == [block_id(1), block_id(2)]


def test_a_block_a_claim_covers_is_not_sent_and_one_it_covers_in_part_is() -> None:
    document = doc(
        claimed(1, "claim00001", PASSED, after=""),
        claimed(2, "claim00002", PASSED, before="We reran the suite and saw that "),
        claimed(3, "claim00003", PASSED, before="Then "),
    )
    covered = covered_ranges(document, {"claim00001", "claim00002", "claim00003"}, [])

    sent = blocks_to_scan(document, covered)

    assert [block.id for block in sent] == [block_id(2)]


def test_only_marks_of_known_claims_cover_text() -> None:
    document = doc(claimed(1, "claim00001", PASSED, after=""))

    assert covered_ranges(document, set(), []) == {}
    assert covered_ranges(document, {"claim00001"}, []) == {block_id(1): [(0, len(PASSED))]}


def test_a_proposal_waiting_to_be_marked_covers_its_text_until_its_paragraph_changes() -> None:
    text = f"We reran it and {PASSED}."
    start = text.index(PASSED)
    document = doc(paragraph(1, text))

    def anchor(block: str = block_id(1), first: int = start) -> PendingAnchor:
        return PendingAnchor(block_id=block, start=first, end=first + len(PASSED), quote=PASSED)

    assert covered_ranges(document, set(), [anchor()]) == {block_id(1): [(start, start + 20)]}
    stale = [
        anchor(first=start - 1),
        anchor(block=block_id(9)),
        anchor(first=400),
    ]
    assert covered_ranges(document, set(), stale) == {}


def test_an_anchor_that_would_split_an_astral_character_covers_nothing() -> None:
    text = "\U0001f9ea Then 6 of 10 tests passed."
    document = doc(paragraph(1, text))
    anchor = PendingAnchor(block_id=block_id(1), start=1, end=9, quote="Then 6 o")

    assert covered_ranges(document, set(), [anchor]) == {}


@pytest.mark.parametrize(
    ("count", "sizes"),
    [
        (0, []),
        (DETECT_BLOCKS_PER_CALL, [DETECT_BLOCKS_PER_CALL]),
        (DETECT_BLOCKS_PER_CALL + 1, [DETECT_BLOCKS_PER_CALL, 1]),
        (2 * DETECT_BLOCKS_PER_CALL + 5, [12, 12, 5]),
    ],
)
def test_blocks_go_to_the_model_in_batches_of_at_most_twelve(count: int, sizes: list[int]) -> None:
    scanned = [_block(number, "Four words in here.") for number in range(count)]

    assert [len(group) for group in batches(scanned)] == sizes


def test_blocks_go_to_the_model_in_batches_of_at_most_six_thousand_characters() -> None:
    half = "x " * (DETECT_CHARS_PER_CALL // 4)
    assert len(half) == DETECT_CHARS_PER_CALL // 2
    scanned = [_block(number, half) for number in range(5)]
    long = _block(9, "y " * DETECT_CHARS_PER_CALL)

    assert [len(group) for group in batches(scanned)] == [2, 2, 1]
    assert [len(group) for group in batches([scanned[0], long, scanned[1]])] == [1, 1, 1]


async def test_the_model_is_given_each_block_with_its_id_and_the_rules(harness: Harness) -> None:
    text = f"We reran it and {PASSED}."

    await _detect(harness, [_block(1, text)], detected())

    asked = harness.client.last_request
    assert asked is not None
    prompt = asked.user_text()
    assert f"[{block_id(1)}]\n{text}" in prompt
    for rule in ("FACTUAL ASSERTIONS", "Do NOT list", "EXACTLY", "leave it out", "opinions"):
        assert rule in prompt


# ---------------------------------------------------------------- what is believed


async def test_an_accepted_quote_is_anchored_in_utf16_units_after_an_astral_character(
    harness: Harness,
) -> None:
    text = f"\U0001f9ea Then {PASSED} in the run."
    block = _block(1, text)

    result = await _detect(harness, [block], detected((block.id, PASSED)))

    (proposal,) = result.proposals
    # The test tube is one character here and two UTF-16 code units there.
    assert text.index(PASSED) == 7
    assert (proposal.start, proposal.end) == (8, 8 + len(PASSED))
    assert utf16_slice(text, proposal.start, proposal.end) == PASSED
    assert (proposal.block_id, proposal.quote, proposal.block_text) == (block.id, PASSED, text)
    assert proposal.anchor == {
        "block_id": block.id,
        "start": 8,
        "end": 8 + len(PASSED),
        "quote": PASSED,
    }
    assert (result.rejected, result.capped) == (0, False)


async def test_a_quote_is_trimmed_of_the_whitespace_around_it(harness: Harness) -> None:
    block = _block(1, f"We reran it and {PASSED} again.")

    result = await _detect(harness, [block], detected((block.id, f"  {PASSED}\n")))

    assert [(p.start, p.end) for p in result.proposals] == [(16, 16 + len(PASSED))]


@pytest.mark.parametrize(
    ("block_ref", "quote", "why"),
    [
        (block_id(9), PASSED, "a block that was not sent"),
        (block_id(1), "7 of 10 tests passed", "words that are not in the block"),
        (block_id(1), "6 of 10 tests Passed", "words that differ in case"),
        (block_id(1), "6 of", "fewer than three words"),
        (block_id(1), "reran the suite " + PASSED, "words from the block spliced together"),
    ],
)
async def test_a_detection_that_is_not_a_quotation_of_a_block_sent_is_dropped_and_counted(
    harness: Harness, block_ref: str, quote: str, why: str
) -> None:
    block = _block(1, f"We reran the suite. We saw that {PASSED} that time.")

    result = await _detect(harness, [block], detected((block_ref, quote)))

    assert (result.proposals, result.rejected) == ((), 1), why


async def test_a_sentence_the_writer_took_out_as_not_a_claim_is_not_proposed_again(
    harness: Harness,
) -> None:
    block = _block(1, f"We reran the suite. We saw that {PASSED} that time. The air was cold.")
    declined = frozenset({claim_hash(f"We saw that {PASSED} that time.")})

    result = await _detect(
        harness,
        [block],
        detected(
            (block.id, f"We saw that {PASSED} that time."),
            (block.id, "The air was cold."),
        ),
        declined=declined,
    )

    assert [p.quote for p in result.proposals] == ["The air was cold."]
    assert result.rejected == 1


async def test_a_declined_sentence_is_known_by_its_words_not_its_spacing(
    harness: Harness,
) -> None:
    block = _block(1, f"We reran the suite.   We saw that  {PASSED}\nthat time.")
    declined = frozenset({claim_hash(f"We saw that {PASSED} that time.")})

    result = await _detect(
        harness,
        [block],
        detected((block.id, f"We saw that  {PASSED}\nthat time.")),
        declined=declined,
    )

    assert (result.proposals, result.rejected) == ((), 1)


async def test_a_quote_that_occurs_twice_in_its_block_is_dropped(harness: Harness) -> None:
    block = _block(1, f"First {PASSED}. Later again {PASSED}.")

    result = await _detect(harness, [block], detected((block.id, PASSED)))

    assert (result.proposals, result.rejected) == ((), 1)


async def test_overlapping_occurrences_of_a_quote_count_as_twice(harness: Harness) -> None:
    block = _block(1, "ab ab ab ab")

    result = await _detect(harness, [block], detected((block.id, "ab ab ab")))

    assert (result.proposals, result.rejected) == ((), 1)


async def test_a_quote_over_text_a_claim_already_covers_is_dropped(harness: Harness) -> None:
    block = _block(1, f"We reran it and {PASSED} here.")
    start = block.text.index(PASSED)

    result = await _detect(
        harness,
        [block],
        detected((block.id, PASSED), (block.id, "We reran it and 6 of")),
        covered={block.id: [(start + 2, start + 8)]},
    )

    assert (result.proposals, result.rejected) == ((), 2)


async def test_a_quote_that_overlaps_one_already_accepted_is_dropped(harness: Harness) -> None:
    block = _block(1, f"We reran it and {PASSED} at night.")

    result = await _detect(
        harness,
        [block],
        detected(
            (block.id, PASSED), (block.id, "tests passed at night"), (block.id, "We reran it")
        ),
    )

    assert [p.quote for p in result.proposals] == ["We reran it", PASSED]
    assert result.rejected == 1


async def test_proposals_are_kept_in_document_order(harness: Harness) -> None:
    first, second = _block(1, "Alpha beta gamma delta."), _block(2, "Epsilon zeta eta theta.")

    result = await _detect(
        harness,
        [first, second],
        detected((second.id, "Epsilon zeta eta"), (first.id, "beta gamma delta")),
    )

    assert [p.quote for p in result.proposals] == ["beta gamma delta", "Epsilon zeta eta"]


async def test_a_check_with_nothing_to_send_makes_no_call(harness: Harness) -> None:
    result = await _detect(harness, [])

    assert result == Detection((), 0, False)
    assert harness.client.received_requests == ()


async def test_a_cancelled_check_asks_for_nothing_more(harness: Harness) -> None:
    result = await _detect(harness, [_block(1, "Alpha beta gamma delta.")], stop=True)

    assert (result.proposals, harness.client.received_requests) == ((), ())


# ---------------------------------------------------------------- the cap


def _numbered(count: int) -> list[Block]:
    return [_block(number, f"Run {number} had {number} fine results.") for number in range(count)]


def _quotes(scanned: list[Block]) -> list[tuple[str, str]]:
    return [(block.id, f"had {number} fine results") for number, block in enumerate(scanned)]


async def test_detection_stops_asking_once_the_cap_is_reached_and_says_so(
    harness: Harness,
) -> None:
    scanned = _numbered(6 * DETECT_BLOCKS_PER_CALL)
    quotes = _quotes(scanned)
    per_call = DETECT_BLOCKS_PER_CALL
    answers = [detected(*quotes[i : i + per_call]) for i in range(0, len(quotes), per_call)]

    result = await _detect(harness, scanned, *answers)

    assert len(result.proposals) == MAX_NEW_CLAIMS_PER_CHECK
    assert result.capped is True
    assert len(harness.client.received_requests) == 5


async def test_exactly_the_cap_with_nothing_left_unread_is_not_capped(harness: Harness) -> None:
    scanned = _numbered(MAX_NEW_CLAIMS_PER_CHECK)
    quotes = _quotes(scanned)
    answers = [detected(*quotes[i : i + 12]) for i in range(0, len(quotes), 12)]

    result = await _detect(harness, scanned, *answers)

    assert (len(result.proposals), result.capped) == (MAX_NEW_CLAIMS_PER_CHECK, False)


async def test_past_the_cap_the_later_claims_in_document_order_are_the_ones_left_out(
    harness: Harness,
) -> None:
    scanned = _numbered(MAX_NEW_CLAIMS_PER_CHECK)
    scanned[-1] = _block(59, "Run 59 had 59 fine results. It also had 60 odd ones.")
    quotes = _quotes(scanned)
    answers = [detected(*quotes[i : i + 12]) for i in range(0, 60, 12)]
    answers[-1]["claims"].append({"block_id": scanned[-1].id, "quote": "also had 60 odd ones"})

    result = await _detect(harness, scanned, *answers)

    assert len(result.proposals) == MAX_NEW_CLAIMS_PER_CHECK
    assert result.proposals[-1].quote == "had 59 fine results"
    assert result.capped is True
