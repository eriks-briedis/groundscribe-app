"""Choosing the source text a draft is written from: what fits, what is cut, what is a sample."""

from __future__ import annotations

import pytest

from groundscribe.drafting import material as drafting_material
from groundscribe.drafting.brief import Brief
from groundscribe.drafting.material import Material, choose_material
from groundscribe.sources import selection
from groundscribe.sources.passages import Passage
from groundscribe.sources.selection import GAP, SourceText


def _passages(source_id: str, name: str, *texts: str) -> list[Passage]:
    return [Passage(source_id, name, ordinal, text) for ordinal, text in enumerate(texts)]


NOTES = _passages(
    "s1",
    "eval-run-notes.md",
    "Suite: retrieval-v2. 6 of 10 tests passed.",
    "Failed: Q3, Q5, Q8, Q9. All four are multi-hop.",
    "Reranker was on for this run.",
)
LUNCH = _passages("s2", "lunch-plans.md", "Lunch is at noon on Friday.", "Bring a coat.")


@pytest.fixture
def budget(monkeypatch: pytest.MonkeyPatch) -> None:
    """Room for about three of the short passages above."""
    monkeypatch.setattr(selection, "MAX_SOURCE_CHARS", 120)


def test_everything_that_fits_is_sent_whole_in_the_order_the_sources_were_added() -> None:
    result = choose_material([*NOTES, *LUNCH], [], Brief(pointers="the tests"))

    assert result == Material(
        sources=(
            SourceText("eval-run-notes.md", "\n\n".join(p.text for p in NOTES)),
            SourceText("lunch-plans.md", "Lunch is at noon on Friday.\n\nBring a coat."),
        ),
        sample=None,
        cut=False,
    )
    assert result.sources_used == 2


def test_with_no_passages_there_is_no_source_text() -> None:
    result = choose_material([], [], Brief(pointers="the tests"))

    assert (result.sources, result.sources_used, result.cut) == ((), 0, False)


@pytest.mark.usefixtures("budget")
@pytest.mark.parametrize(
    ("pointers", "notes", "reader", "kept"),
    [
        ("which tests failed, Q3 and multi-hop", None, None, ["Failed: Q3"]),
        (None, "the reranker", None, ["Reranker was on"]),
        (None, None, "friday lunch", ["Lunch is at noon"]),
        ("which tests failed", "the reranker", None, ["Failed: Q3", "Reranker was on"]),
    ],
)
def test_when_it_does_not_fit_the_passages_sharing_words_with_the_brief_come_first(
    pointers: str | None, notes: str | None, reader: str | None, kept: list[str]
) -> None:
    brief = Brief(pointers=pointers, notes=notes, reader=reader)

    result = choose_material([*NOTES, *LUNCH], [], brief)

    sent = "\n".join(item.text for item in result.sources)
    assert result.cut
    assert all(start in sent for start in kept)


def test_chosen_passages_stay_in_their_own_order_with_a_gap_wherever_some_were_left_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(selection, "MAX_SOURCE_CHARS", 80)
    run = _passages(
        "s1",
        "eval-run-notes.md",
        "Intro of the run.",
        "Failed: Q3, Q5, Q8, Q9. All four are multi-hop.",
        "Unrelated filler words that nobody asked for.",
        "Reranker was on for this run.",
        "Tail: the run took four minutes.",
    )

    result = choose_material([*run, *LUNCH], [], Brief(pointers="Reranker, and Failed Q3"))

    assert result.sources == (
        SourceText(
            "eval-run-notes.md", f"{GAP}\n\n{run[1].text}\n\n{GAP}\n\n{run[3].text}\n\n{GAP}"
        ),
    )
    assert result.cut


@pytest.mark.usefixtures("budget")
def test_with_no_words_to_rank_by_the_budget_goes_to_the_openings_of_the_sources_in_turn() -> None:
    result = choose_material([*NOTES, *LUNCH], [], Brief(reader=None))

    assert result.cut
    assert result.sources == (
        SourceText("eval-run-notes.md", f"{NOTES[0].text}\n\n{NOTES[1].text}\n\n{GAP}"),
        SourceText("lunch-plans.md", f"{LUNCH[0].text}\n\n{GAP}"),
    )


@pytest.mark.usefixtures("budget")
def test_what_no_passage_matches_is_filled_from_the_openings_too() -> None:
    result = choose_material([*NOTES, *LUNCH], [], Brief(pointers="submarine"))

    assert [item.name for item in result.sources] == ["eval-run-notes.md", "lunch-plans.md"]
    assert result.sources[0].text.startswith(NOTES[0].text)


@pytest.mark.usefixtures("budget")
def test_a_passage_larger_than_the_whole_budget_is_left_out_and_the_rest_still_sent() -> None:
    huge = Passage("s1", "eval-run-notes.md", 0, "x" * 500)
    small = Passage("s1", "eval-run-notes.md", 1, "A short passage.")

    result = choose_material([huge, small], [], Brief(pointers="x passage"))

    assert result.sources == (SourceText("eval-run-notes.md", f"{GAP}\n\nA short passage."),)
    assert result.cut


@pytest.mark.usefixtures("budget")
def test_when_nothing_fits_no_source_is_used() -> None:
    result = choose_material([Passage("s1", "a.md", 0, "x" * 500)], [], Brief(pointers="x"))

    assert (result.sources, result.sources_used, result.cut) == ((), 0, True)


def test_the_start_of_the_writers_drafts_is_a_sample_and_never_a_source() -> None:
    old = _passages("d1", "old-draft.md", "I like short sentences.", "I rarely use adverbs.")

    result = choose_material([], old, Brief(pointers="the tests"))

    assert result == Material(
        sources=(), sample="I like short sentences.\n\nI rarely use adverbs.", cut=False
    )
    assert result.sources_used == 0


def test_a_sample_is_cut_to_its_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(drafting_material, "MAX_VOICE_SAMPLE_CHARS", 12)
    old = _passages("d1", "old-draft.md", "I like short sentences.")

    assert choose_material([], old, Brief()).sample == "I like short"


@pytest.mark.parametrize("texts", [[], [" "], ["\n\n"]])
def test_a_sample_with_no_words_is_none(texts: list[str]) -> None:
    assert choose_material([], _passages("d1", "old-draft.md", *texts), Brief()).sample is None
