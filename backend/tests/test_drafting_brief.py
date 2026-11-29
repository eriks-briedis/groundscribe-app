"""A brief: what it says about itself, and how it travels in a job's payload."""

from __future__ import annotations

import pytest

from groundscribe.drafting.brief import Brief, DraftLength, draft_key

FULL = Brief(
    pointers="Why the eval failed",
    notes="I expected better.",
    reader="Engineers who run evals",
    length=DraftLength.LONG,
    voice="Dry and plain",
    source_ids=("s1", "s2"),
)


@pytest.mark.parametrize("brief", [FULL, Brief(), Brief(source_ids=())])
def test_a_brief_survives_the_payload_of_a_job(brief: Brief) -> None:
    assert Brief.from_payload(brief.to_payload()) == brief


def test_the_payload_is_plain_data_with_every_field() -> None:
    assert FULL.to_payload() == {
        "pointers": "Why the eval failed",
        "notes": "I expected better.",
        "reader": "Engineers who run evals",
        "length": "long",
        "voice": "Dry and plain",
        "source_ids": ["s1", "s2"],
    }
    assert Brief().to_payload()["source_ids"] is None


@pytest.mark.parametrize(
    ("brief", "blank"),
    [
        (Brief(), True),
        (Brief(reader="Engineers", voice="Dry"), True),
        (Brief(pointers="x"), False),
        (Brief(notes="x"), False),
    ],
)
def test_a_brief_with_no_pointers_and_no_notes_is_blank(brief: Brief, blank: bool) -> None:
    assert brief.is_blank is blank


def test_the_words_to_rank_sources_by_are_the_pointers_the_notes_and_the_reader() -> None:
    assert FULL.ranking_text == "Why the eval failed I expected better. Engineers who run evals"
    assert Brief(notes="only this").ranking_text == "only this"
    assert Brief(voice="Dry").ranking_text == ""


@pytest.mark.parametrize(
    ("length", "fewest", "most", "tokens"),
    [
        (DraftLength.SHORT, 400, 600, 16_000),
        (DraftLength.MEDIUM, 900, 1200, 20_000),
        (DraftLength.LONG, 1500, 2000, 24_000),
    ],
)
def test_each_length_has_a_word_range_and_an_output_budget(
    length: DraftLength, fewest: int, most: int, tokens: int
) -> None:
    assert (length.min_words, length.words, length.output_tokens) == (fewest, most, tokens)


def test_one_draft_is_live_per_project() -> None:
    assert draft_key("p1") == "draft:p1"
    assert draft_key("p1") != draft_key("p2")
