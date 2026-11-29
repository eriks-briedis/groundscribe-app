"""The figure cross-check: digits only, compared as numbers."""

from __future__ import annotations

import pytest

from groundscribe.checking.numbers import figures, first_missing, missing_figures, value_of


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("6 of 10 tests passed", ["6", "10"]),
        ("1,200 requests", ["1,200"]),
        ("3.5 seconds and 3,5 minutes", ["3.5", "3,5"]),
        ("95% of runs", ["95%"]),
        ("took 200ms", ["200"]),
        ("Q3 failed", []),
        ("retrieval-v2 and H100 and mp3", []),
        ("six of ten tests passed", []),
        ("It was 10.", ["10"]),
        ("From 2026-03-04", ["2026", "03", "04"]),
    ],
)
def test_figures_are_the_digits_that_are_not_part_of_a_word(text: str, found: list[str]) -> None:
    assert figures(text) == found


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("6", "6.0"),
        ("1,200", "1200"),
        ("12,345.60", "12345.6"),
        ("3,5", "3.5"),
        ("95%", "95"),
        ("100", "100.00"),
        ("0.50", "0.5"),
    ],
)
def test_figures_that_are_worth_the_same_have_the_same_value(one: str, other: str) -> None:
    assert value_of(one) == value_of(other)


@pytest.mark.parametrize(("one", "other"), [("6", "60"), ("1.200", "1200"), ("3.5", "35")])
def test_figures_that_are_worth_something_else_do_not(one: str, other: str) -> None:
    assert value_of(one) != value_of(other)


def test_a_version_number_is_only_equal_to_itself() -> None:
    assert value_of("6.5.1") == "6.5.1"
    assert value_of("6.5.1") != value_of("6.5")


@pytest.mark.parametrize(
    ("claim", "passage", "missing"),
    [
        ("6 of 10 tests passed", "Suite: retrieval-v2. 6 of 10 tests passed.", None),
        ("9 of 10 tests passed", "Suite: retrieval-v2. 6 of 10 tests passed.", "9"),
        ("6 of 12 tests passed", "6 of 10 tests passed.", "12"),
        ("1,200 users signed up", "1200 users signed up", None),
        ("1,201 users signed up", "1200 users signed up", "1,201"),
        ("95% of requests succeeded", "95% of requests succeeded", None),
        ("96% of requests succeeded", "95% of requests succeeded", "96%"),
        ("It took 3.50 s", "It took 3.5 s", None),
        ("It took 3.6 s", "It took 3.5 s", "3.6"),
        ("Q3 failed in retrieval-v2", "Failed: Q3 in retrieval-v2", None),
        ("Q3 failed in retrieval-v2", "Failed: Q5 in retrieval-v3", None),
        ("The reranker was off", "Reranker was on for this run.", None),
        ("The 95th percentile held", "95th percentile: 180 ms", None),
        ("Latency was 200 ms", "Latency was 200ms", None),
    ],
)
def test_the_first_figure_of_the_claim_the_passage_lacks_is_named_as_written(
    claim: str, passage: str, missing: str | None
) -> None:
    assert first_missing(claim, passage) == missing


@pytest.mark.parametrize(
    ("text", "sources", "missing"),
    [
        ("6 of 10 passed", ["6 of 10 tests passed"], []),
        ("9 of 10 passed", ["6 of 10 tests passed"], ["9"]),
        ("9 of 10 passed, 9 again", ["6 of 10 tests passed"], ["9"]),
        ("9 then 7 then 9.0", [], ["9", "7"]),
        ("6 in 3 runs", ["6 of 10", "three runs: 3"], []),
        ("1,200 and 1200.0", ["1200"], []),
        ("3.5 s", ["3,5 s"], []),
        ("95% of 7", ["95%"], ["7"]),
        ("Q3 and H100", [], []),
        ("no figures at all", ["6 of 10"], []),
        ("", ["6"], []),
    ],
)
def test_the_figures_no_source_states_are_listed_once_each_as_written(
    text: str, sources: list[str], missing: list[str]
) -> None:
    assert missing_figures(text, *sources) == missing
