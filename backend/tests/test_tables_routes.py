"""Tables from sources over HTTP: what a source offers, and where each linked table stands."""

from __future__ import annotations

from typing import Any

import pytest

from account_helpers import Browser, ClientResponse
from document_helpers import doc, origin_of, paragraph, table, table_id, text
from groundscribe.app.runtime import Runtime
from groundscribe.document import Document
from project_helpers import article_path, create_article, create_project, open_document, saved
from source_helpers import pasted, read_sources, replace, uploaded

RESULTS = "test,suite,passed\nQ1,retrieval-v2,yes\nQ2,retrieval-v2,no\nQ3,retrieval-v3,yes\n"
COLUMNS = ["test", "passed"]


def _tables(browser: Browser, project_id: str, source_id: str) -> ClientResponse:
    return browser.get(f"/projects/{project_id}/sources/{source_id}/tables")


def _page(
    browser: Browser, project_id: str, source_id: str, index: int = 0, **query: int
) -> ClientResponse:
    return browser.get(
        f"/projects/{project_id}/sources/{source_id}/tables/{index}", params=query or None
    )


def _links(browser: Browser, project: dict[str, Any]) -> list[dict[str, Any]]:
    response = browser.get(f"{article_path(project)}/tables")
    assert response.status_code == 200, response.text
    return list(response.json()["tables"])


def _fresh(browser: Browser, project: dict[str, Any], number: int = 1) -> ClientResponse:
    return browser.get(f"{article_path(project)}/tables/{table_id(number)}/fresh")


def _save(browser: Browser, project: dict[str, Any], document: Document) -> None:
    saved(browser, project, document, open_document(browser, project)["etag"])


def _copy(source_id: str, *, revision: int = 1, rows: list[int] | None = None) -> Document:
    """An article holding the table a writer made of the ``test`` and ``passed`` columns of
    ``RESULTS``: rows 1 and 3, copied from ``revision``."""
    chosen = rows or [1, 3]
    values = {1: ["Q1", "yes"], 2: ["Q2", "no"], 3: ["Q3", "yes"]}
    return doc(
        paragraph(1, "Results follow."),
        table(
            1,
            ["Test", "Passed"],
            *(values[row] for row in chosen),
            origin=origin_of(source_id, revision, COLUMNS, chosen),
        ),
    )


@pytest.fixture
def created(writer: Browser) -> dict[str, Any]:
    """The project as it was made, with its first article."""
    return create_project(writer)


@pytest.fixture
def project(created: dict[str, Any]) -> str:
    return str(created["id"])


@pytest.fixture
def results(writer: Browser, runtime: Runtime, project: str) -> str:
    """The id of a read source holding ``RESULTS``."""
    source_id = str(uploaded(writer, project, "results.csv", RESULTS.encode())["id"])
    read_sources(runtime)
    return source_id


# ---------------------------------------------------------------- the tables of a source


def test_a_csv_file_is_one_table_named_for_its_source(
    writer: Browser, project: str, results: str
) -> None:
    response = _tables(writer, project, results)

    assert response.status_code == 200
    assert response.json() == {
        "tables": [
            {
                "index": 0,
                "label": "results.csv",
                "columns": ["test", "suite", "passed"],
                "row_count": 3,
            }
        ]
    }


def test_the_rows_of_a_table_are_numbered_from_one_under_the_header_as_row_zero(
    writer: Browser, project: str, results: str
) -> None:
    response = _page(writer, project, results)

    assert response.status_code == 200
    assert response.json() == {
        "columns": ["test", "suite", "passed"],
        "rows": [
            {"row": 1, "cells": ["Q1", "retrieval-v2", "yes"]},
            {"row": 2, "cells": ["Q2", "retrieval-v2", "no"]},
            {"row": 3, "cells": ["Q3", "retrieval-v3", "yes"]},
        ],
        "row_count": 3,
        "revision": 1,
    }


def test_a_page_of_rows_is_cut_by_offset_and_limit_and_still_says_how_many_there_are(
    writer: Browser, project: str, results: str
) -> None:
    page = _page(writer, project, results, offset=1, limit=1).json()

    assert [row["row"] for row in page["rows"]] == [2]
    assert page["row_count"] == 3
    assert _page(writer, project, results, offset=3).json()["rows"] == []


@pytest.mark.parametrize("query", [{"limit": 0}, {"limit": 501}, {"offset": -1}])
def test_a_page_asked_for_beyond_the_limits_is_refused(
    writer: Browser, project: str, results: str, query: dict[str, int]
) -> None:
    assert _page(writer, project, results, **query).status_code == 422


def test_a_table_that_is_not_there_is_not_found(
    writer: Browser, project: str, results: str
) -> None:
    response = _page(writer, project, results, 1)

    assert (response.status_code, response.json()) == (404, {"detail": "No such table."})
    assert _tables(writer, project, "no-such-source").status_code == 404


def test_the_columns_of_a_table_are_made_distinct_and_never_empty(
    writer: Browser, runtime: Runtime, project: str
) -> None:
    source_id = uploaded(writer, project, "odd.csv", b"a,,a,\n1,2,3,4\n")["id"]
    read_sources(runtime)

    page = _page(writer, project, source_id).json()

    assert page["columns"] == ["a", "Column 2", "a (2)", "Column 4"]
    assert page["rows"] == [{"row": 1, "cells": ["1", "2", "3", "4"]}]


def test_the_pipe_tables_of_a_markdown_source_are_its_tables_in_order(
    writer: Browser, runtime: Runtime, project: str
) -> None:
    notes = (
        "# Runs\n\n| test | passed |\n| --- | ---: |\n| Q1 | yes |\n| Q2 | no |\n\n"
        "Words between.\n\n## Costs\n\n| item | euros |\n| - | - |\n| tokens | 12 |\n"
    )
    source_id = pasted(writer, project, "run-notes", notes)["id"]
    read_sources(runtime)

    listed = _tables(writer, project, source_id).json()["tables"]
    second = _page(writer, project, source_id, 1).json()

    assert listed == [
        {"index": 0, "label": "Runs", "columns": ["test", "passed"], "row_count": 2},
        {"index": 1, "label": "Costs", "columns": ["item", "euros"], "row_count": 1},
    ]
    assert second["rows"] == [{"row": 1, "cells": ["tokens", "12"]}]


def test_a_source_without_a_table_has_an_empty_list(
    writer: Browser, runtime: Runtime, project: str
) -> None:
    source_id = pasted(writer, project, "run-notes", "# Run\n\nSix of ten passed.\n")["id"]
    read_sources(runtime)

    assert _tables(writer, project, source_id).json() == {"tables": []}
    assert _page(writer, project, source_id).status_code == 404


def test_a_source_that_has_not_been_read_yet_has_no_tables(writer: Browser, project: str) -> None:
    source_id = uploaded(writer, project, "results.csv", RESULTS.encode())["id"]

    assert _tables(writer, project, source_id).json() == {"tables": []}
    assert _page(writer, project, source_id).status_code == 404


def test_a_replaced_source_offers_the_tables_of_its_newest_revision_that_was_read(
    writer: Browser, runtime: Runtime, project: str, results: str
) -> None:
    assert replace(writer, project, results, "results.csv", b"a,b\n1,2\n").status_code == 201
    read_sources(runtime)

    page = _page(writer, project, results).json()

    assert (page["columns"], page["revision"]) == (["a", "b"], 2)
    assert replace(writer, project, results, "results.csv", b"  \n").status_code == 201
    read_sources(runtime)
    assert _page(writer, project, results).json()["revision"] == 2


# ---------------------------------------------------------------- where a linked table stands


def test_a_table_as_it_was_copied_is_current(
    writer: Browser, project: str, results: str, created: dict[str, Any]
) -> None:
    _save(writer, created, _copy(results))

    assert _links(writer, created) == [
        {
            "table_id": table_id(1),
            "source_id": results,
            "source_title": "results.csv",
            "state": "current",
            "rows": [1, 3],
            "columns": COLUMNS,
            "changed_by_hand": [],
            "stale": [],
            "missing_rows": [],
            "missing_columns": [],
        }
    ]


def test_only_the_saved_article_has_tables_and_only_those_with_an_origin_are_listed(
    writer: Browser, project: str, results: str, created: dict[str, Any]
) -> None:
    assert _links(writer, created) == []
    by_hand = table(2, ["A"], ["x"])
    document = _copy(results)
    document["content"].append(by_hand)

    _save(writer, created, document)

    assert [link["table_id"] for link in _links(writer, created)] == [table_id(1)]
    second = create_article(writer, created)
    other = {**created, "article": second}
    assert _links(writer, other) == []
    assert _fresh(writer, other).status_code == 404


def test_a_cell_edited_by_hand_is_marked_by_its_place_in_the_table(
    writer: Browser, project: str, results: str, created: dict[str, Any]
) -> None:
    document = _copy(results)
    document["content"][1]["content"][2]["content"][1]["content"] = [text("maybe")]
    _save(writer, created, document)

    (link,) = _links(writer, created)

    assert link["state"] == "current"
    assert link["changed_by_hand"] == [{"row_index": 1, "column_index": 1}]


def test_a_renamed_header_is_not_a_change_by_hand(
    writer: Browser, project: str, results: str, created: dict[str, Any]
) -> None:
    document = _copy(results)
    document["content"][1]["content"][0]["content"][0]["content"] = [text("Outcome")]
    _save(writer, created, document)

    assert _links(writer, created)[0]["changed_by_hand"] == []


def test_a_changed_value_in_the_source_makes_the_table_out_of_date_and_says_which_cell(
    writer: Browser, runtime: Runtime, project: str, results: str, created: dict[str, Any]
) -> None:
    _save(writer, created, _copy(results))
    changed = RESULTS.replace("Q1,retrieval-v2,yes", "Q1,retrieval-v2,flaky")
    replace(writer, project, results, "results.csv", changed.encode())
    read_sources(runtime)

    (link,) = _links(writer, created)

    assert link["state"] == "out_of_date"
    assert link["stale"] == [{"row_index": 0, "column_index": 1, "now": "flaky"}]
    assert (link["missing_rows"], link["missing_columns"], link["changed_by_hand"]) == ([], [], [])


def test_a_change_outside_the_chosen_cells_leaves_the_table_current(
    writer: Browser, runtime: Runtime, project: str, results: str, created: dict[str, Any]
) -> None:
    _save(writer, created, _copy(results))
    changed = RESULTS.replace("Q2,retrieval-v2,no", "Q2,retrieval-v9,maybe") + "Q4,x,y\n"
    replace(writer, project, results, "results.csv", changed.encode())
    read_sources(runtime)

    assert _links(writer, created)[0]["state"] == "current"


def test_a_new_revision_with_the_same_values_is_current(
    writer: Browser, runtime: Runtime, project: str, results: str, created: dict[str, Any]
) -> None:
    _save(writer, created, _copy(results))
    replace(writer, project, results, "results.csv", RESULTS.encode())
    read_sources(runtime)

    assert _links(writer, created)[0]["state"] == "current"


def test_a_row_that_is_gone_from_the_source_is_missing_and_its_cells_are_stale(
    writer: Browser, runtime: Runtime, project: str, results: str, created: dict[str, Any]
) -> None:
    _save(writer, created, _copy(results))
    replace(writer, project, results, "results.csv", b"test,suite,passed\nQ1,retrieval-v2,yes\n")
    read_sources(runtime)

    (link,) = _links(writer, created)

    assert (link["state"], link["missing_rows"], link["missing_columns"]) == (
        "out_of_date",
        [3],
        [],
    )
    assert link["stale"] == [
        {"row_index": 1, "column_index": 0, "now": None},
        {"row_index": 1, "column_index": 1, "now": None},
    ]


def test_a_column_that_is_gone_from_the_source_is_missing_by_name(
    writer: Browser, runtime: Runtime, project: str, results: str, created: dict[str, Any]
) -> None:
    _save(writer, created, _copy(results))
    replace(writer, project, results, "results.csv", b"test,suite\nQ1,retrieval-v2\nQ2,a\nQ3,b\n")
    read_sources(runtime)

    (link,) = _links(writer, created)

    assert (link["state"], link["missing_rows"], link["missing_columns"]) == (
        "out_of_date",
        [],
        ["passed"],
    )
    assert link["stale"] == [
        {"row_index": 0, "column_index": 1, "now": None},
        {"row_index": 1, "column_index": 1, "now": None},
    ]


def test_a_table_updated_after_a_row_or_column_went_is_current_and_still_says_what_is_gone(
    writer: Browser, runtime: Runtime, project: str, results: str, created: dict[str, Any]
) -> None:
    replace(writer, project, results, "results.csv", b"test,suite\nQ1,retrieval-v2\n")
    read_sources(runtime)
    # What "Update from source" leaves: the cells the source has no value for stay as they were,
    # and the table notes the revision it was brought up to date from.
    _save(writer, created, _copy(results, revision=2))

    (link,) = _links(writer, created)

    assert (link["state"], link["stale"]) == ("current", [])
    assert (link["missing_rows"], link["missing_columns"]) == ([3], ["passed"])


def test_a_row_that_comes_back_makes_a_table_that_lacked_it_out_of_date(
    writer: Browser, runtime: Runtime, project: str, results: str, created: dict[str, Any]
) -> None:
    replace(writer, project, results, "results.csv", b"test,suite,passed\nQ1,retrieval-v2,yes\n")
    read_sources(runtime)
    _save(writer, created, _copy(results, revision=2))
    replace(writer, project, results, "results.csv", RESULTS.encode())
    read_sources(runtime)

    (link,) = _links(writer, created)

    assert (link["state"], link["missing_rows"]) == ("out_of_date", [])
    assert link["stale"] == [
        {"row_index": 1, "column_index": 0, "now": "Q3"},
        {"row_index": 1, "column_index": 1, "now": "yes"},
    ]


def test_a_source_replaced_by_a_file_with_no_such_table_has_lost_every_chosen_cell(
    writer: Browser, runtime: Runtime, project: str, results: str, created: dict[str, Any]
) -> None:
    _save(writer, created, _copy(results))
    replace(writer, project, results, "results.md", b"# Run\n\nSix of ten passed.\n")
    read_sources(runtime)

    (link,) = _links(writer, created)

    assert (link["state"], link["missing_rows"], link["missing_columns"]) == (
        "out_of_date",
        [1, 3],
        COLUMNS,
    )
    assert len(link["stale"]) == 4


def test_a_revision_that_could_not_be_read_does_not_make_the_table_out_of_date(
    writer: Browser, runtime: Runtime, project: str, results: str, created: dict[str, Any]
) -> None:
    _save(writer, created, _copy(results))
    replace(writer, project, results, "results.csv", b"  \n")
    read_sources(runtime)

    assert _links(writer, created)[0]["state"] == "current"


def test_a_table_copied_from_a_later_revision_is_compared_with_that_one(
    writer: Browser, runtime: Runtime, project: str, results: str, created: dict[str, Any]
) -> None:
    changed = RESULTS.replace("Q1,retrieval-v2,yes", "Q1,retrieval-v2,flaky")
    replace(writer, project, results, "results.csv", changed.encode())
    read_sources(runtime)
    document = _copy(results, revision=2)
    document["content"][1]["content"][1]["content"][1]["content"] = [text("flaky")]
    _save(writer, created, document)

    (link,) = _links(writer, created)

    assert (link["state"], link["stale"], link["changed_by_hand"]) == ("current", [], [])


def test_a_table_of_a_markdown_source_is_found_by_its_place_among_the_tables(
    writer: Browser, runtime: Runtime, project: str, created: dict[str, Any]
) -> None:
    notes = "| a |\n| - |\n| 1 |\n\nWords.\n\n| b | c |\n| - | - |\n| 2 | 3 |\n| 4 | 5 |\n"
    source_id = pasted(writer, project, "run-notes", notes)["id"]
    read_sources(runtime)
    document = doc(
        table(
            1,
            ["B", "C"],
            ["4", "5"],
            origin=origin_of(source_id, 1, ["b", "c"], [2], index=1),
        )
    )
    _save(writer, created, document)

    (link,) = _links(writer, created)

    assert (link["state"], link["source_title"]) == ("current", "run-notes")
    assert _fresh(writer, created).json()["rows"] == [{"row": 2, "cells": ["4", "5"]}]


def test_a_source_that_was_never_read_has_nothing_to_compare_or_to_update_from(
    writer: Browser, project: str, created: dict[str, Any]
) -> None:
    unread = uploaded(writer, project, "results.csv", RESULTS.encode())["id"]
    _save(writer, created, _copy(unread))

    (link,) = _links(writer, created)
    response = _fresh(writer, created)

    assert (link["state"], link["stale"], link["missing_rows"], link["missing_columns"]) == (
        "current",
        [],
        [1, 3],
        COLUMNS,
    )
    assert (response.status_code, response.json()) == (
        409,
        {"detail": "No revision of the source has been read."},
    )


def test_a_deleted_source_leaves_its_table_with_nothing_to_compare(
    writer: Browser, project: str, results: str, created: dict[str, Any]
) -> None:
    document = _copy(results)
    document["content"][1]["content"][1]["content"][0]["content"] = [text("by hand")]
    _save(writer, created, document)
    assert writer.delete(f"/projects/{project}/sources/{results}").status_code == 204

    (link,) = _links(writer, created)

    assert link == {
        "table_id": table_id(1),
        "source_id": results,
        "source_title": None,
        "state": "source_removed",
        "rows": [1, 3],
        "columns": COLUMNS,
        "changed_by_hand": [],
        "stale": [],
        "missing_rows": [],
        "missing_columns": [],
    }
    assert _fresh(writer, created).status_code == 404


def test_a_source_of_another_project_is_no_source_of_this_ones_table(
    writer: Browser, runtime: Runtime, results: str
) -> None:
    elsewhere = create_project(writer)
    _save(writer, elsewhere, _copy(results))

    (link,) = _links(writer, elsewhere)

    assert (link["state"], link["source_title"]) == ("source_removed", None)
    assert _fresh(writer, elsewhere).status_code == 404


# ---------------------------------------------------------------- updating from the source


def test_the_fresh_values_are_the_chosen_rows_and_columns_of_the_newest_revision(
    writer: Browser, runtime: Runtime, project: str, results: str, created: dict[str, Any]
) -> None:
    _save(writer, created, _copy(results))
    changed = RESULTS.replace("Q3,retrieval-v3,yes", "Q3,retrieval-v3,no")
    replace(writer, project, results, "results.csv", changed.encode())
    read_sources(runtime)

    response = _fresh(writer, created)

    assert response.status_code == 200
    assert response.json() == {
        "table_id": table_id(1),
        "source_id": results,
        "revision": 2,
        "columns": COLUMNS,
        "rows": [{"row": 1, "cells": ["Q1", "yes"]}, {"row": 3, "cells": ["Q3", "no"]}],
    }


def test_what_the_source_no_longer_has_is_null_in_the_fresh_values(
    writer: Browser, runtime: Runtime, project: str, results: str, created: dict[str, Any]
) -> None:
    _save(writer, created, _copy(results))
    replace(writer, project, results, "results.csv", b"test,suite\nQ1,retrieval-v2\n")
    read_sources(runtime)

    assert _fresh(writer, created).json()["rows"] == [
        {"row": 1, "cells": ["Q1", None]},
        {"row": 3, "cells": [None, None]},
    ]


def test_a_table_that_is_not_in_the_saved_article_or_has_no_origin_has_no_fresh_values(
    writer: Browser, project: str, results: str, created: dict[str, Any]
) -> None:
    document = _copy(results)
    document["content"].append(table(2, ["A"], ["x"]))
    _save(writer, created, document)

    for number in (2, 3):
        response = _fresh(writer, created, number)
        assert (response.status_code, response.json()) == (404, {"detail": "No such table."})


def test_a_table_is_not_in_the_article_before_it_is_saved(
    writer: Browser, project: str, results: str, created: dict[str, Any]
) -> None:
    assert _fresh(writer, created).status_code == 404
