"""What of the model's answer is kept for the writer, and what is refused."""

from __future__ import annotations

import pytest

from groundscribe.revising.errors import RevisionStopped
from groundscribe.revising.limits import (
    MAX_OUTPUT_TOKENS,
    MIN_OUTPUT_TOKENS,
    output_tokens,
    tokens_estimate,
)
from groundscribe.revising.material import Material
from groundscribe.revising.verify import verify
from groundscribe.revising.writer import Answer
from groundscribe.sources.selection import SourceSelection, SourceText

ARTICLE = "# Title\n\nWe ran 10 tests and 6 of 10 passed.\n\nSecond paragraph.\n"


def _material(
    notes: tuple[str, ...] = ("Shorten it.",), sources: tuple[SourceText, ...] = ()
) -> Material:
    return Material(notes=notes, article=ARTICLE, sources=SourceSelection(sources, cut=False))


def test_an_answer_with_an_article_that_differs_is_a_revision() -> None:
    revision = verify(Answer("# Title\n\nSecond paragraph.", "Cut the first."), _material())

    assert (revision.markdown, revision.note, revision.unverified_figures) == (
        "# Title\n\nSecond paragraph.",
        "Cut the first.",
        (),
    )


def test_an_answer_with_no_article_is_refused() -> None:
    with pytest.raises(RevisionStopped, match="the model sent back no article"):
        verify(Answer("", "I could not."), _material())


@pytest.mark.parametrize(
    "same",
    [
        ARTICLE,
        ARTICLE.strip(),
        "\n\n# Title\n\n\n\nWe ran 10 tests and 6 of 10 passed.\n\n\nSecond paragraph.\n\n\n",
        "# Title  \n\nWe  ran 10\ttests and 6 of 10 passed.\n\nSecond paragraph.   ",
    ],
)
def test_an_article_that_says_what_the_article_says_is_no_revision(same: str) -> None:
    with pytest.raises(RevisionStopped) as stopped:
        verify(Answer(same, "It is fine as it is."), _material())

    assert str(stopped.value) == "The model proposed no change: It is fine as it is."


def test_no_change_without_a_note_has_the_fixed_sentence() -> None:
    with pytest.raises(RevisionStopped) as stopped:
        verify(Answer(ARTICLE.strip(), None), _material())

    assert str(stopped.value) == "The model proposed no change. Reword the notes and try again."


@pytest.mark.parametrize(
    "different",
    [
        "# Title\n\nWe ran 10 tests and 6 of 10 passed.\nSecond paragraph.",
        "# Title\n\nWe ran 10 tests and 6 of 10 passed.\n\nSecond  paragraph!",
        "# Title\n\nSecond paragraph.\n\nWe ran 10 tests and 6 of 10 passed.",
        "# Title\n\nWe ran 10 tests and 6 of 10\n\npassed.\n\nSecond paragraph.",
    ],
)
def test_a_join_a_move_a_split_or_a_new_word_is_a_change(different: str) -> None:
    assert verify(Answer(different, None), _material()).markdown == different


def test_figures_that_the_article_the_notes_and_the_sources_state_are_not_listed() -> None:
    sources = (SourceText("run.md", "Q3, Q5 and Q9 failed in 2024."),)
    material = _material(("Add the 14 queries.",), sources)

    revision = verify(
        Answer("# Title\n\n10 tests, 6 of 10, 14 queries, Q9 and Q3, in 2024: 23% better.", None),
        material,
    )

    assert revision.unverified_figures == ("23%",)


def test_figures_are_read_as_the_writer_reads_them() -> None:
    revision = verify(
        Answer("# Title\n\n1**0**0 tests, [see 77](https://e.com/88), 2&#48; more", None),
        _material(),
    )

    assert revision.unverified_figures == ("100", "77", "20")


def test_the_budget_is_three_times_the_article_but_never_under_or_over_its_bounds() -> None:
    assert tokens_estimate("x" * 4) == 1 and tokens_estimate("x" * 5) == 2
    assert output_tokens("x" * 40) == MIN_OUTPUT_TOKENS == 16_000
    assert output_tokens("x" * 24_000) == 18_000
    assert output_tokens("x" * 40_000) == 30_000
    assert output_tokens("x" * 400_000) == MAX_OUTPUT_TOKENS == 32_000


TABLE = (
    "| Suite | Passed |\n| :--- | ---: |\n| retrieval-v2 | 6 of 10 |\n| retrieval-v3 | 10 of 10 |"
)
WITH_A_TABLE = f"# Title\n\nWe ran 10 tests.\n\n{TABLE}\n\nSecond paragraph.\n"


def _material_with_a_table() -> Material:
    return Material(
        notes=("Shorten it.",), article=WITH_A_TABLE, sources=SourceSelection((), False)
    )


def test_a_revision_that_leaves_the_tables_as_they_are_is_kept() -> None:
    answer = WITH_A_TABLE.replace("We ran 10 tests.", "Ten tests ran.")

    assert verify(Answer(answer, None), _material_with_a_table()).markdown == answer


def test_a_table_that_was_only_respaced_or_realigned_is_the_same_table() -> None:
    respaced = (
        "|Suite|Passed|\n|---|:---:|\n|  retrieval-v2  |6 of 10|\n| retrieval-v3 | 10 of 10 |"
    )
    answer = f"# Title\n\nTen tests ran.\n\n{respaced}\n\nSecond paragraph.\n"

    assert verify(Answer(answer, None), _material_with_a_table()).markdown == answer


def test_a_heading_above_a_table_may_be_reworded() -> None:
    material = Material(
        notes=("Shorten it.",),
        article=f"## Results\n\n{TABLE}\n",
        sources=SourceSelection((), False),
    )

    assert verify(Answer(f"## What ran\n\n{TABLE}\n", None), material).markdown.startswith("##")


@pytest.mark.parametrize(
    "answer",
    [
        WITH_A_TABLE.replace("6 of 10", "7 of 10"),
        WITH_A_TABLE.replace("| retrieval-v3 | 10 of 10 |", ""),
        WITH_A_TABLE.replace("| Suite |", "| Run |"),
        WITH_A_TABLE.replace(TABLE, "Suite: retrieval-v2, 6 of 10."),
        WITH_A_TABLE + "\n| A | B |\n| --- | --- |\n| 1 | 2 |\n",
        WITH_A_TABLE.replace(TABLE, f"{TABLE}\n| retrieval-v4 | 3 of 10 |"),
    ],
    ids=["a cell", "a row", "a header", "the table gone", "a table added", "a row added"],
)
def test_a_revision_whose_tables_are_not_the_articles_is_refused(answer: str) -> None:
    with pytest.raises(RevisionStopped) as stopped:
        verify(
            Answer(answer.replace("Second paragraph.", "Another."), None), _material_with_a_table()
        )

    assert str(stopped.value) == (
        "The model changed a table of the article, or added one, and tables are changed by hand. "
        "Try again."
    )


def test_an_article_without_tables_may_not_gain_one() -> None:
    with pytest.raises(RevisionStopped, match="changed a table of the article, or added one"):
        verify(Answer(f"{ARTICLE}\n{TABLE}\n", None), _material())
