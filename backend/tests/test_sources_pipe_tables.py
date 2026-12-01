"""Pipe tables in Markdown: which lines are one, and what its header and rows are."""

from __future__ import annotations

import time

import pytest

from groundscribe.sources.pipe_tables import PipeTable, read_pipe_tables

RESULTS = (
    "| Suite | Passed |\n| --- | ---: |\n| retrieval-v2 | 6 of 10 |\n| retrieval-v3 | 10 of 10 |\n"
)


def test_a_table_is_its_header_and_the_rows_under_the_delimiter_row() -> None:
    assert read_pipe_tables(RESULTS) == [
        PipeTable(
            None,
            ("Suite", "Passed"),
            (("retrieval-v2", "6 of 10"), ("retrieval-v3", "10 of 10")),
        )
    ]


@pytest.mark.parametrize(
    "written",
    [
        "Suite | Passed\n--- | ---\nv2 | 6",
        "| Suite | Passed\n| --- | ---\n| v2 | 6",
        "Suite | Passed |\n--- | --- |\nv2 | 6 |",
        "|Suite|Passed|\n|:-:|--:|\n|v2|6|",
        "  | Suite |   Passed |\n  | :--- | -----: |\n | v2   |  6  |",
    ],
)
def test_the_pipes_at_the_ends_the_spaces_and_the_alignments_do_not_change_the_cells(
    written: str,
) -> None:
    assert read_pipe_tables(written) == [PipeTable(None, ("Suite", "Passed"), (("v2", "6"),))]


def test_an_escaped_pipe_is_a_character_of_the_cell() -> None:
    (table,) = read_pipe_tables("| a \\| b | c |\n| --- | --- |\n| 1 \\| 2 | 3 |\n")

    assert (table.header, table.rows) == (("a | b", "c"), (("1 | 2", "3"),))


def test_a_pipe_with_a_backslash_right_before_it_is_in_its_cell_whatever_comes_before() -> None:
    # As the web app's import reads it (the same line is in markdown.test.ts), and the inverse of
    # an export, which puts a backslash before every pipe: the code `\|a` is written `\\|a`.
    (table,) = read_pipe_tables("| a | b |\n| - | - |\n| x\\\\|y | z |\n")

    assert table.rows == (("x\\|y", "z"),)


def test_a_row_is_as_wide_as_the_header() -> None:
    (table,) = read_pipe_tables("| a | b |\n| - | - |\n| 1 |\n| 1 | 2 | 3 |\n")

    assert table.rows == (("1", ""), ("1", "2"))


def test_a_table_may_have_one_column_or_no_rows() -> None:
    assert read_pipe_tables("| a |\n| - |\n| 1 |\n") == [PipeTable(None, ("a",), (("1",),))]
    assert read_pipe_tables("| a | b |\n| - | - |\n") == [PipeTable(None, ("a", "b"), ())]


def test_a_table_ends_at_the_first_line_without_a_pipe() -> None:
    text = "| a |\n| - |\n| 1 |\nThen some words.\n| 2 |\n"

    assert read_pipe_tables(text) == [PipeTable(None, ("a",), (("1",),))]


def test_a_table_may_follow_the_line_of_a_paragraph_without_a_blank_line() -> None:
    assert read_pipe_tables("Results:\n| a |\n| - |\n| 1 |\n") == [
        PipeTable(None, ("a",), (("1",),))
    ]


def test_each_table_has_the_heading_above_it() -> None:
    text = (
        "| zero |\n| - |\n| 0 |\n\n"
        "# Results\n\nIntro.\n\n| a |\n| - |\n| 1 |\n\n"
        "### Later ###\n\n| b |\n| - |\n| 2 |\n\n"
        "| c |\n| - |\n| 3 |\n"
    )

    assert [(table.heading, table.header) for table in read_pipe_tables(text)] == [
        (None, ("zero",)),
        ("Results", ("a",)),
        ("Later", ("b",)),
        ("Later", ("c",)),
    ]


def test_a_heading_with_no_words_is_no_heading() -> None:
    assert read_pipe_tables("#\n\n| a |\n| - |\n")[0].heading is None


@pytest.mark.parametrize(
    ("line", "words"),
    [
        ("# Results", "Results"),
        ("   ## Results   ", "Results"),
        ("###### Results ######", "Results"),
        ("# Results #", "Results"),
        ("# C#", "C#"),
        ("# #", None),
        ("#\tTabbed", "Tabbed"),
        ("    # Indented", None),
        ("####### Seven", None),
        ("#Results", None),
    ],
)
def test_the_words_of_a_heading_are_what_is_between_the_hashes(
    line: str, words: str | None
) -> None:
    assert read_pipe_tables(f"{line}\n\n| a |\n| - |\n")[0].heading == words


@pytest.mark.parametrize(
    "line",
    ["# " + " " * 200_000, "# a" + " " * 200_000 + "b", "| " + "a" * 100_000 + "\\" * 100_000],
    ids=["spaces", "words, spaces, words", "backslashes"],
)
def test_a_very_long_line_is_read_in_a_blink(line: str) -> None:
    started = time.monotonic()

    read_pipe_tables(f"{line}\n\n| a |\n| - |\n| 1 |\n")

    assert time.monotonic() - started < 2


@pytest.mark.parametrize(
    "text",
    [
        "```\n| a |\n| - |\n| 1 |\n```\n",
        "~~~md\n| a |\n| - |\n| 1 |\n~~~\n",
        "> | a |\n> | - |\n> | 1 |\n",
        "    | a |\n    | - |\n    | 1 |\n",
        "\t| a |\n\t| - |\n",
        "- | a |\n- | - |\n- | 1 |\n",
        "| a | b |\n| - |\n| 1 | 2 |\n",
        "| a | b |\n| :-: | :: |\n",
        "| a | b |\n| x | y |\n",
        "| a | b |\n",
        "| a | b |\n\n| - | - |\n",
        "a, b\n---\n",
        "|\n|\n",
    ],
    ids=[
        "backtick fence",
        "tilde fence",
        "quotation",
        "indented code",
        "tab-indented code",
        "list item",
        "delimiter row too narrow",
        "delimiter row without hyphens",
        "no delimiter row",
        "header alone",
        "blank line before the delimiter row",
        "an underlined line",
        "no cells",
    ],
)
def test_lines_that_are_not_a_pipe_table_are_not_read_as_one(text: str) -> None:
    assert read_pipe_tables(text) == []


def test_a_fence_nothing_closes_is_text_like_any_other() -> None:
    assert len(read_pipe_tables("```\n\n| a |\n| - |\n| 1 |\n")) == 1


def test_a_text_without_a_table_has_none() -> None:
    assert read_pipe_tables("# Run\n\nSuite: retrieval-v2. 6 of 10 tests passed.\n") == []
