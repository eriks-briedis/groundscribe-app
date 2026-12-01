"""The tables of a source: which a file has, how their columns and rows are told apart."""

from __future__ import annotations

import pytest

from groundscribe.sources.tables import SourceTable, addressable, read_tables, value_of

RESULTS = "test,suite,passed\nQ1,retrieval-v2,yes\nQ2,retrieval-v2,no\n"


def test_a_csv_file_is_one_table_named_for_its_source_with_the_header_as_columns() -> None:
    assert read_tables("Eval results", "results.csv", RESULTS) == [
        SourceTable(
            0,
            "Eval results",
            ("test", "suite", "passed"),
            (("Q1", "retrieval-v2", "yes"), ("Q2", "retrieval-v2", "no")),
        )
    ]


def test_a_tsv_file_and_a_csv_file_with_another_delimiter_are_read_by_their_header() -> None:
    (tabbed,) = read_tables("t", "results.tsv", "a\tb\n1\t2\n")
    (semicolons,) = read_tables("t", "results.csv", "a;b\n1;2\n")

    assert (tabbed.columns, tabbed.rows) == (("a", "b"), (("1", "2"),))
    assert (semicolons.columns, semicolons.rows) == (("a", "b"), (("1", "2"),))


def test_a_value_has_its_line_breaks_read_as_spaces_and_its_edges_trimmed() -> None:
    (table,) = read_tables("t", "r.csv", 'name,note\n" Q1 ","line one\nline two"\n')

    assert table.rows == (("Q1", "line one line two"),)
    assert value_of("  a\nb \n") == "a b"


def test_a_row_is_as_wide_as_the_header() -> None:
    (table,) = read_tables("t", "r.csv", "a,b\n1\n1,2,3\n")

    assert table.rows == (("1", ""), ("1", "2"))


def test_a_file_with_a_header_only_is_a_table_without_rows() -> None:
    (table,) = read_tables("t", "r.csv", "a,b\n")

    assert (table.columns, table.rows) == (("a", "b"), ())


def test_the_pipe_tables_of_a_markdown_file_are_its_tables_in_order_with_their_headings() -> None:
    text = (
        "# Runs\n\n| a | b |\n| - | - |\n| 1 | 2 |\n\nSome words.\n\n| c |\n| - |\n| 3 |\n| 4 |\n"
    )

    first, second = read_tables("Notes", "notes.md", text)

    assert (first.index, first.label, first.columns, first.rows) == (
        0,
        "Runs",
        ("a", "b"),
        (("1", "2"),),
    )
    assert (second.index, second.label, second.columns, second.rows) == (
        1,
        "Runs (2)",
        ("c",),
        (("3",), ("4",)),
    )


def test_a_pipe_table_with_no_heading_above_it_is_called_table_and_its_place() -> None:
    text = "| a |\n| - |\n| 1 |\n\n| b |\n| - |\n| 2 |\n"

    assert [table.label for table in read_tables("Notes", "notes.md", text)] == [
        "Table 1",
        "Table 2",
    ]


def test_tables_under_one_heading_get_a_number_each_that_no_other_label_has() -> None:
    table = "| a |\n| - |\n| 1 |\n"
    text = f"# Runs\n\n{table}\n{table}\n# Runs (2)\n\n{table}\n# Runs\n\n{table}"

    assert [each.label for each in read_tables("Notes", "notes.md", text)] == [
        "Runs",
        "Runs (2)",
        "Runs (2) (2)",
        "Runs (3)",
    ]


@pytest.mark.parametrize("file_name", ["notes.txt", "report.pdf", "report.docx", "image.png"])
def test_a_file_of_another_kind_has_no_tables_even_if_its_text_looks_like_one(
    file_name: str,
) -> None:
    assert read_tables("Notes", file_name, "| a |\n| - |\n| 1 |\n") == []


def test_columns_that_are_empty_or_repeated_are_made_distinct_by_a_rule() -> None:
    assert addressable(["a", "", "a", "a", "", "b"]) == [
        "a",
        "Column 2",
        "a (2)",
        "a (3)",
        "Column 5",
        "b",
    ]
    assert addressable(["", "Column 1", "Column 1 (2)", "Column 1"]) == [
        "Column 1",
        "Column 1 (2)",
        "Column 1 (2) (2)",
        "Column 1 (3)",
    ]


def test_the_columns_of_a_file_are_the_distinct_names() -> None:
    (table,) = read_tables("t", "r.csv", "x,,x,\n1,2,3,4\n")

    assert table.columns == ("x", "Column 2", "x (2)", "Column 4")


def test_a_value_is_found_by_row_number_and_column_name() -> None:
    (table,) = read_tables("t", "r.csv", RESULTS)

    assert table.value(1, "test") == "Q1"
    assert table.value(2, "passed") == "no"
    assert table.value(0, "test") is None
    assert table.value(3, "test") is None
    assert table.value(1, "missing") is None
