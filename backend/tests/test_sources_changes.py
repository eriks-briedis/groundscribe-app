"""Replacing a file keeps the earlier revision, and says which passages are new."""

from __future__ import annotations

from typing import Any

import pytest

from account_helpers import Browser
from groundscribe.app.runtime import Runtime
from groundscribe.sources.changes import Changes, compare
from project_helpers import create_project
from source_helpers import read_sources, replace, segments, source, uploaded

# ---------------------------------------------------------------- comparing


@pytest.mark.parametrize(
    ("previous", "current", "added", "removed"),
    [
        (["a", "b", "c"], ["a", "b", "c"], [], 0),
        (["a", "b", "c"], ["a", "x", "c"], [1], 1),
        (["a", "b", "c"], ["a", "x", "b", "c"], [1], 0),
        (["a", "b", "c"], ["a", "c"], [], 1),
        (["a", "b", "c"], ["a", "b", "c", "d"], [3], 0),
        (["a", "b", "c"], ["x", "y", "z"], [0, 1, 2], 3),
        (["a", "b", "c"], [], [], 3),
        ([], ["a", "b"], [0, 1], 0),
        (["a", "a"], ["a"], [], 1),
    ],
)
def test_segments_are_compared_by_their_hashes_in_order(
    previous: list[str], current: list[str], added: list[int], removed: int
) -> None:
    assert compare(previous, current) == Changes(added=added, removed=removed)


# ---------------------------------------------------------------- over HTTP

V1 = "# Run\n\nSuite: retrieval-v2. 6 of 10 tests passed.\n\nOld index, same suite: 7 of 10.\n"


def _changes(browser: Browser, project_id: str, source_id: str, ordinal: int) -> dict[str, Any]:
    response = browser.get(
        f"/projects/{project_id}/sources/{source_id}/revisions/{ordinal}/changes"
    )
    assert response.status_code == 200, response.text
    return dict(response.json())


def _line_of_history(writer: Browser, runtime: Runtime, *texts: str) -> tuple[str, str]:
    """A project whose source was added as ``texts[0]`` and replaced by each of the others."""
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", texts[0].encode())
    read_sources(runtime)
    for text in texts[1:]:
        assert replace(writer, project["id"], added["id"], "eval-run-notes.md", text.encode())
        read_sources(runtime)
    return project["id"], added["id"]


def test_the_first_revision_has_nothing_before_it_to_differ_from(
    writer: Browser, runtime: Runtime
) -> None:
    project_id, source_id = _line_of_history(writer, runtime, V1)

    assert _changes(writer, project_id, source_id, 1) == {
        "previous_ordinal": None,
        "added": [],
        "removed_count": 0,
    }


def test_an_edited_passage_is_added_and_the_one_it_replaced_is_counted_as_removed(
    writer: Browser, runtime: Runtime
) -> None:
    edited = V1.replace("7 of 10", "9 of 10")
    project_id, source_id = _line_of_history(writer, runtime, V1, edited)

    assert _changes(writer, project_id, source_id, 2) == {
        "previous_ordinal": 1,
        "added": [2],
        "removed_count": 1,
    }


def test_an_inserted_passage_is_added_and_nothing_is_removed(
    writer: Browser, runtime: Runtime
) -> None:
    inserted = V1.replace("Old index", "Reranker was on.\n\nOld index")
    project_id, source_id = _line_of_history(writer, runtime, V1, inserted)

    assert _changes(writer, project_id, source_id, 2) == {
        "previous_ordinal": 1,
        "added": [2],
        "removed_count": 0,
    }


def test_a_deleted_passage_adds_nothing_and_is_counted_as_removed(
    writer: Browser, runtime: Runtime
) -> None:
    deleted = "# Run\n\nOld index, same suite: 7 of 10.\n"
    project_id, source_id = _line_of_history(writer, runtime, V1, deleted)

    assert _changes(writer, project_id, source_id, 2) == {
        "previous_ordinal": 1,
        "added": [],
        "removed_count": 1,
    }


def test_each_revision_is_compared_with_the_one_just_before_it(
    writer: Browser, runtime: Runtime
) -> None:
    second = V1.replace("7 of 10", "9 of 10")
    third = second + "\nTODO: rerun with chunk overlap.\n"
    project_id, source_id = _line_of_history(writer, runtime, V1, second, third)

    assert _changes(writer, project_id, source_id, 3) == {
        "previous_ordinal": 2,
        "added": [3],
        "removed_count": 0,
    }
    assert _changes(writer, project_id, source_id, 2)["previous_ordinal"] == 1


def test_a_revision_the_same_as_the_one_before_changes_nothing(
    writer: Browser, runtime: Runtime
) -> None:
    project_id, source_id = _line_of_history(writer, runtime, V1, V1)

    assert _changes(writer, project_id, source_id, 2) == {
        "previous_ordinal": 1,
        "added": [],
        "removed_count": 0,
    }


def test_after_an_unreadable_revision_everything_in_the_next_is_new(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "whiteboard-photo.png", b"\x89PNG")
    read_sources(runtime)
    replace(writer, project["id"], added["id"], "eval-run-notes.md", V1.encode())
    read_sources(runtime)

    assert _changes(writer, project["id"], added["id"], 2) == {
        "previous_ordinal": 1,
        "added": [0, 1, 2],
        "removed_count": 0,
    }


def test_changes_are_refused_for_a_revision_that_has_no_text(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", V1.encode())
    base = f"/projects/{project['id']}/sources/{added['id']}/revisions/1/changes"

    while_waiting = writer.get(base)
    read_sources(runtime)
    replace(writer, project["id"], added["id"], "whiteboard-photo.png", b"\x89PNG")
    read_sources(runtime)
    unreadable = writer.get(base.replace("revisions/1", "revisions/2"))

    assert while_waiting.status_code == unreadable.status_code == 409
    assert unreadable.json() == {
        "detail": "This revision has not been read, so there is nothing to compare."
    }


# ---------------------------------------------------------------- replacing


def test_a_replacement_becomes_the_current_revision_and_the_earlier_one_stays_readable(
    writer: Browser, runtime: Runtime
) -> None:
    edited = V1.replace("7 of 10", "9 of 10")
    project_id, source_id = _line_of_history(writer, runtime, V1, edited)

    detail = source(writer, project_id, source_id)
    first = segments(writer, project_id, source_id, ordinal=1)
    second = segments(writer, project_id, source_id, ordinal=2)

    assert [revision["ordinal"] for revision in detail["revisions"]] == [2, 1]
    assert detail["revision"]["ordinal"] == 2
    assert [s["text"] for s in first["segments"]][2] == "Old index, same suite: 7 of 10."
    assert [s["text"] for s in second["segments"]][2] == "Old index, same suite: 9 of 10."
    base = f"/projects/{project_id}/sources/{source_id}/revisions"
    assert writer.get(f"{base}/1/text").json()["text"] == V1
    assert writer.get(f"{base}/1/original").content == V1.encode()
    assert writer.get(f"{base}/2/original").content == edited.encode()


def test_a_replacement_is_read_by_a_job_of_its_own_and_waits_until_then(
    writer: Browser, runtime: Runtime
) -> None:
    project_id, source_id = _line_of_history(writer, runtime, V1)

    response = replace(writer, project_id, source_id, "eval-run-notes.md", b"New text.")

    assert response.status_code == 201
    revision = response.json()["revision"]
    assert (revision["ordinal"], revision["status"]) == (2, "processing")
    assert writer.get(f"/jobs/{revision['job_id']}").json()["kind"] == "extract_source"
    older = source(writer, project_id, source_id)["revisions"][1]
    assert (older["ordinal"], older["status"]) == (1, "ready")


def test_the_name_is_kept_unless_a_new_one_is_given(writer: Browser, runtime: Runtime) -> None:
    project_id, source_id = _line_of_history(writer, runtime, V1)

    kept = replace(writer, project_id, source_id, "renamed-on-disk.md", b"x").json()
    renamed = replace(writer, project_id, source_id, "other.md", b"x", name="Run notes").json()

    assert kept["name"] == "eval-run-notes.md"
    assert renamed["name"] == "Run notes"
    assert [
        revision["ordinal"] for revision in source(writer, project_id, source_id)["revisions"]
    ] == [
        3,
        2,
        1,
    ]


def test_a_replacement_that_is_another_kind_of_file_changes_how_it_is_read(
    writer: Browser, runtime: Runtime
) -> None:
    project_id, source_id = _line_of_history(writer, runtime, V1)

    replaced = replace(
        writer, project_id, source_id, "retrieval-results.csv", b"test,passed\nQ1,6\n"
    )
    read_sources(runtime)

    assert replaced.json()["media_type"] == "text/csv"
    current = source(writer, project_id, source_id)["revision"]
    assert (current["locator_kind"], current["segment_count"]) == ("row", 2)
    assert source(writer, project_id, source_id)["revisions"][1]["locator_kind"] == "line"


def test_a_replacement_name_must_be_usable_and_nothing_is_added_when_it_is_not(
    writer: Browser, runtime: Runtime
) -> None:
    project_id, source_id = _line_of_history(writer, runtime, V1)

    response = replace(writer, project_id, source_id, "eval-run-notes.md", b"x", name="n" * 201)

    assert response.status_code == 422
    assert response.json()["field"] == "name"
    assert len(source(writer, project_id, source_id)["revisions"]) == 1
