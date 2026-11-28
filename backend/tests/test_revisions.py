"""Version history over HTTP: list, read, name, restore, compare."""

from __future__ import annotations

from typing import Any

import pytest

from account_helpers import Browser, SteppedClock
from document_helpers import block_id, doc, heading, paragraph
from groundscribe.document import Document
from project_helpers import create_project, open_document, revisions, saved

ORIGINAL = doc(
    heading(1, "Notes on a failed retrieval eval"),
    paragraph(2, "We moved the suite. 6 of 10 tests passed."),
    paragraph(3, "The reranker was switched off for this run."),
)
EDITED = doc(
    heading(1, "Notes on a failed retrieval eval"),
    paragraph(2, "We moved the suite. 9 of 10 tests passed."),
    paragraph(3, "The reranker was switched off for this run."),
)


@pytest.fixture
def project_id(writer: Browser) -> str:
    """A project with two revisions: ``ORIGINAL``, then ``EDITED`` saved on purpose."""
    project = create_project(writer, document=ORIGINAL)
    etag = open_document(writer, project["id"])["etag"]
    saved(writer, project["id"], EDITED, etag, checkpoint=True)
    return str(project["id"])


def _etag(writer: Browser, project_id: str) -> str:
    return str(open_document(writer, project_id)["etag"])


def _document(writer: Browser, project_id: str, ordinal: int) -> Document:
    document: Document = writer.get(f"/projects/{project_id}/revisions/{ordinal}").json()[
        "document"
    ]
    return document


def _diff(writer: Browser, project_id: str, ordinal: int, **query: Any) -> dict[str, Any]:
    response = writer.get(f"/projects/{project_id}/revisions/{ordinal}/diff", params=query)
    assert response.status_code == 200, response.text
    return dict(response.json())


def _changes(found: dict[str, Any]) -> list[tuple[str, str]]:
    return [(block["change"], block["block_id"]) for block in found["blocks"]]


# ---------------------------------------------------------------- listing and reading


def test_revisions_are_listed_newest_first_and_only_the_head_is_marked(
    writer: Browser, project_id: str
) -> None:
    newest, oldest = revisions(writer, project_id)

    assert set(newest) == {
        "ordinal",
        "kind",
        "name",
        "summary",
        "word_count",
        "created_at",
        "updated_at",
        "is_head",
    }
    assert (newest["ordinal"], newest["kind"], newest["is_head"]) == (2, "saved", True)
    assert (oldest["ordinal"], oldest["kind"], oldest["is_head"]) == (1, "created", False)
    assert newest["word_count"] == oldest["word_count"] == 23


def test_a_revision_is_read_with_the_document_it_holds(writer: Browser, project_id: str) -> None:
    first = writer.get(f"/projects/{project_id}/revisions/1").json()

    assert first["document"] == ORIGINAL
    assert (first["ordinal"], first["is_head"]) == (1, False)
    assert _document(writer, project_id, 2) == EDITED


@pytest.mark.parametrize("ordinal", ["0", "3", "-1"])
def test_a_revision_that_does_not_exist_is_not_found(
    writer: Browser, project_id: str, ordinal: str
) -> None:
    base = f"/projects/{project_id}/revisions/{ordinal}"
    attempts = [
        writer.get(base),
        writer.patch(base, json={"name": "Named"}),
        writer.post(f"{base}/restore", json={"base_etag": "", "force": True}),
        writer.get(f"{base}/diff"),
    ]

    assert [(a.status_code, a.json()) for a in attempts] == [
        (404, {"detail": "No such revision."})
    ] * 4


def test_an_ordinal_that_is_not_a_number_is_a_malformed_request(
    writer: Browser, project_id: str
) -> None:
    assert writer.get(f"/projects/{project_id}/revisions/latest").status_code == 422


# ---------------------------------------------------------------- naming


def test_a_version_can_be_named_and_its_name_cleared(writer: Browser, project_id: str) -> None:
    named = writer.patch(
        f"/projects/{project_id}/revisions/1", json={"name": "  First full draft "}
    )

    assert (named.status_code, named.json()["name"]) == (200, "First full draft")
    assert [r["name"] for r in revisions(writer, project_id)] == [None, "First full draft"]

    cleared = writer.patch(f"/projects/{project_id}/revisions/1", json={"name": None})

    assert (cleared.status_code, cleared.json()["name"]) == (200, None)


def test_naming_a_version_changes_neither_its_document_nor_its_dates(
    writer: Browser, project_id: str, clock: SteppedClock
) -> None:
    before = writer.get(f"/projects/{project_id}/revisions/1").json()
    clock.advance(hours=1)

    writer.patch(f"/projects/{project_id}/revisions/1", json={"name": "Baseline"})

    after = writer.get(f"/projects/{project_id}/revisions/1").json()
    assert after == {**before, "name": "Baseline"}


def test_a_refused_name_says_which_input_it_is_about(writer: Browser, project_id: str) -> None:
    response = writer.patch(f"/projects/{project_id}/revisions/1", json={"name": "x" * 81})

    assert response.json() == {
        "detail": "A version name must be 1 to 80 characters long.",
        "field": "name",
    }


@pytest.mark.parametrize("body", [{}, {"name": ""}, {"name": "   "}, {"name": "x" * 81}])
def test_a_name_is_one_to_eighty_characters(
    writer: Browser, project_id: str, body: dict[str, object]
) -> None:
    assert writer.patch(f"/projects/{project_id}/revisions/1", json=body).status_code == 422
    assert (
        writer.patch(f"/projects/{project_id}/revisions/1", json={"name": "x" * 80}).status_code
        == 200
    )


# ---------------------------------------------------------------- restoring


def test_restoring_adds_a_new_head_with_the_old_document_and_keeps_history(
    writer: Browser, project_id: str, clock: SteppedClock
) -> None:
    clock.advance(minutes=5)

    response = writer.post(
        f"/projects/{project_id}/revisions/1/restore",
        json={"base_etag": _etag(writer, project_id)},
    )

    assert response.status_code == 200
    restored = response.json()
    assert set(restored) == {"etag", "revision", "document"}
    assert restored["document"] == ORIGINAL
    assert restored["revision"]["ordinal"] == 3
    assert (restored["revision"]["kind"], restored["revision"]["summary"]) == (
        "restored",
        "Restored revision 1",
    )
    assert restored["revision"]["is_head"] is True
    opened = open_document(writer, project_id)
    assert (opened["document"], opened["etag"]) == (ORIGINAL, restored["etag"])
    assert [(r["ordinal"], r["kind"], r["is_head"]) for r in revisions(writer, project_id)] == [
        (3, "restored", True),
        (2, "saved", False),
        (1, "created", False),
    ]
    assert _document(writer, project_id, 1) == ORIGINAL
    assert _document(writer, project_id, 2) == EDITED


def test_a_restored_document_has_the_etag_it_had_when_it_was_current(writer: Browser) -> None:
    project = create_project(writer, document=ORIGINAL)
    first_etag = _etag(writer, project["id"])
    current = saved(writer, project["id"], EDITED, first_etag)

    restored = writer.post(
        f"/projects/{project['id']}/revisions/1/restore", json={"base_etag": current["etag"]}
    ).json()

    assert restored["etag"] == first_etag


def test_restoring_over_a_change_from_elsewhere_is_refused_and_changes_nothing(
    writer: Browser, project_id: str
) -> None:
    current = open_document(writer, project_id)

    response = writer.post(
        f"/projects/{project_id}/revisions/1/restore", json={"base_etag": "what-this-tab-had"}
    )

    assert response.status_code == 409
    assert response.json()["current_etag"] == current["etag"]
    assert response.json()["current_revision"] == current["revision"]
    assert open_document(writer, project_id)["document"] == EDITED
    assert len(revisions(writer, project_id)) == 2


def test_restoring_can_be_forced_and_still_deletes_nothing(
    writer: Browser, project_id: str
) -> None:
    response = writer.post(
        f"/projects/{project_id}/revisions/1/restore",
        json={"base_etag": "what-this-tab-had", "force": True},
    )

    assert response.status_code == 200
    assert _document(writer, project_id, 2) == EDITED
    assert len(revisions(writer, project_id)) == 3


def test_a_restore_must_say_what_it_is_based_on(writer: Browser, project_id: str) -> None:
    assert writer.post(f"/projects/{project_id}/revisions/1/restore", json={}).status_code == 422


def test_the_title_follows_a_restored_document(writer: Browser) -> None:
    project = create_project(writer, document=doc(heading(1, "Before")))
    current = saved(writer, project["id"], doc(heading(1, "After")), _etag(writer, project["id"]))

    writer.post(
        f"/projects/{project['id']}/revisions/1/restore", json={"base_etag": current["etag"]}
    )

    assert writer.get("/projects").json()[0]["title"] == "Before"


# ---------------------------------------------------------------- comparing


def test_a_revision_is_compared_with_the_head_unless_told_otherwise(
    writer: Browser, project_id: str
) -> None:
    found = _diff(writer, project_id, 1)

    assert set(found) == {"revision", "against", "granularity", "summary", "blocks"}
    assert (found["revision"]["ordinal"], found["against"]["ordinal"]) == (1, 2)
    assert found["against"]["is_head"] is True
    assert found["granularity"] == "word"
    assert found["summary"] == {"words_added": 1, "words_removed": 1}
    assert _diff(writer, project_id, 1, against="head") == found
    assert _diff(writer, project_id, 1, against=2) == found


def test_an_edit_is_a_changed_block_with_word_level_segments(
    writer: Browser, project_id: str
) -> None:
    title, edited, untouched = _diff(writer, project_id, 1)["blocks"]

    assert title == {
        "change": "unchanged",
        "block_type": "heading",
        "block_id": block_id(1),
        "segments": [{"op": "equal", "text": "Notes on a failed retrieval eval"}],
    }
    assert edited == {
        "change": "changed",
        "block_type": "paragraph",
        "block_id": block_id(2),
        "segments": [
            {"op": "equal", "text": "We moved the suite. "},
            {"op": "delete", "text": "6"},
            {"op": "insert", "text": "9"},
            {"op": "equal", "text": " of 10 tests passed."},
        ],
    }
    assert untouched["change"] == "unchanged"


def test_comparing_the_other_way_round_swaps_inserts_and_deletes(
    writer: Browser, project_id: str
) -> None:
    found = _diff(writer, project_id, 2, against=1)

    assert (found["revision"]["ordinal"], found["against"]["ordinal"]) == (2, 1)
    assert {"op": "delete", "text": "9"} in found["blocks"][1]["segments"]
    assert {"op": "insert", "text": "6"} in found["blocks"][1]["segments"]


def test_inserted_deleted_and_moved_blocks_are_told_apart(writer: Browser) -> None:
    before = doc(
        paragraph(1, "one"), paragraph(2, "two"), paragraph(3, "three"), paragraph(4, "four")
    )
    after = doc(
        paragraph(4, "four"), paragraph(1, "one"), paragraph(5, "a new one"), paragraph(3, "three")
    )
    project = create_project(writer, document=before)
    saved(writer, project["id"], after, _etag(writer, project["id"]))

    found = _diff(writer, project["id"], 1)

    assert _changes(found) == [
        ("moved", block_id(4)),
        ("unchanged", block_id(1)),
        ("removed", block_id(2)),
        ("added", block_id(5)),
        ("unchanged", block_id(3)),
    ]
    assert found["summary"] == {"words_added": 3, "words_removed": 1}


def test_a_revision_compared_with_itself_has_no_changes(writer: Browser, project_id: str) -> None:
    found = _diff(writer, project_id, 2)

    assert {block["change"] for block in found["blocks"]} == {"unchanged"}
    assert found["summary"] == {"words_added": 0, "words_removed": 0}


@pytest.mark.parametrize("against", ["latest", "0", "-2", "1.5", ""])
def test_against_is_an_ordinal_or_head(writer: Browser, project_id: str, against: str) -> None:
    response = writer.get(f"/projects/{project_id}/revisions/1/diff", params={"against": against})

    assert response.status_code == 422


def test_comparing_with_a_revision_that_does_not_exist_is_not_found(
    writer: Browser, project_id: str
) -> None:
    response = writer.get(f"/projects/{project_id}/revisions/1/diff", params={"against": 9})

    assert (response.status_code, response.json()) == (404, {"detail": "No such revision."})
