"""What makes two wordings of a claim the same: layout, and nothing else."""

from __future__ import annotations

import pytest

from groundscribe.claims.hashing import claim_hash, normalise

NO_BREAK_SPACE = "\N{NO-BREAK SPACE}"
E_ACUTE = "\N{LATIN SMALL LETTER E WITH ACUTE}"
COMBINING_ACUTE = "\N{COMBINING ACUTE ACCENT}"


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("6 of 10 tests passed", "6 of  10   tests passed"),
        ("6 of 10 tests passed", "  6 of 10 tests passed\n"),
        ("6 of 10\ntests passed", "6 of 10 tests passed"),
        (f"6 of 10{NO_BREAK_SPACE}tests\tpassed", "6 of 10 tests passed"),
        (f"Caf{E_ACUTE} opened", f"Cafe{COMBINING_ACUTE} opened"),
    ],
)
def test_wordings_that_differ_only_in_layout_or_unicode_form_have_one_hash(
    first: str, second: str
) -> None:
    assert claim_hash(first) == claim_hash(second)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("6 of 10 tests passed", "9 of 10 tests passed"),
        ("6 of 10 tests passed", "6 of 10 Tests passed"),
        ("6 of 10 tests passed", "6 of 10 tests passed."),
        ("6 of 10 tests passed", "6 of 10 testspassed"),
    ],
)
def test_wordings_that_differ_in_a_word_a_case_or_punctuation_have_different_hashes(
    first: str, second: str
) -> None:
    assert claim_hash(first) != claim_hash(second)


def test_the_hash_is_the_sha256_of_the_normalised_text() -> None:
    assert claim_hash("  6 of  10 ") == (
        "9f1b26eea525378205b7999fb91e7c1ca3cf934dddeb55c201f718223afdaab2"
    )


def test_normalising_trims_collapses_and_composes() -> None:
    assert normalise(f"  Cafe{COMBINING_ACUTE} \n opened\t") == f"Caf{E_ACUTE} opened"
