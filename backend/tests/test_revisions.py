"""Version history over HTTP: list, read, name, restore, compare."""

from __future__ import annotations

import threading
import time
from typing import Any

import pytest
from sqlalchemy import Select, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import ORMExecuteState

from account_helpers import Browser, SteppedClock, add_user
from document_helpers import block_id, doc, heading, paragraph
from groundscribe.app.runtime import Runtime
from groundscribe.document import Document
from groundscribe.projects.content import prepare
from groundscribe.projects.library import ProjectLibrary
from groundscribe.projects.models import Article
from groundscribe.projects.revisions import RevisionLog
from groundscribe.projects.saving import DocumentSaver
from project_helpers import article_path, create_project, open_document, revisions, saved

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
OTHER = doc(heading(1, "Notes on a failed retrieval eval"), paragraph(2, "Typed afterwards."))


@pytest.fixture
def project(writer: Browser) -> dict[str, Any]:
    """A project with two revisions: ``ORIGINAL``, then ``EDITED`` saved on purpose."""
    project = create_project(writer, document=ORIGINAL)
    etag = open_document(writer, project)["etag"]
    saved(writer, project, EDITED, etag, checkpoint=True)
    return project


def _etag(writer: Browser, project: dict[str, Any]) -> str:
    return str(open_document(writer, project)["etag"])


def _document(writer: Browser, project: dict[str, Any], ordinal: int) -> Document:
    document: Document = writer.get(f"{article_path(project)}/revisions/{ordinal}").json()[
        "document"
    ]
    return document


def _diff(writer: Browser, project: dict[str, Any], ordinal: int, **query: Any) -> dict[str, Any]:
    response = writer.get(f"{article_path(project)}/revisions/{ordinal}/diff", params=query)
    assert response.status_code == 200, response.text
    return dict(response.json())


def _changes(found: dict[str, Any]) -> list[tuple[str, str]]:
    return [(block["change"], block["block_id"]) for block in found["blocks"]]


# ---------------------------------------------------------------- listing and reading


def test_revisions_are_listed_newest_first_and_only_the_head_is_marked(
    writer: Browser, project: dict[str, Any]
) -> None:
    newest, oldest = revisions(writer, project)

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


def test_a_revision_is_read_with_the_document_it_holds(
    writer: Browser, project: dict[str, Any]
) -> None:
    first = writer.get(f"{article_path(project)}/revisions/1").json()

    assert first["document"] == ORIGINAL
    assert (first["ordinal"], first["is_head"]) == (1, False)
    assert _document(writer, project, 2) == EDITED


@pytest.mark.parametrize("ordinal", ["0", "3", "-1"])
def test_a_revision_that_does_not_exist_is_not_found(
    writer: Browser, project: dict[str, Any], ordinal: str
) -> None:
    base = f"{article_path(project)}/revisions/{ordinal}"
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
    writer: Browser, project: dict[str, Any]
) -> None:
    assert writer.get(f"{article_path(project)}/revisions/latest").status_code == 422


# ---------------------------------------------------------------- naming


def test_a_version_can_be_named_and_its_name_cleared(
    writer: Browser, project: dict[str, Any]
) -> None:
    named = writer.patch(
        f"{article_path(project)}/revisions/1", json={"name": "  First full draft "}
    )

    assert (named.status_code, named.json()["name"]) == (200, "First full draft")
    assert [r["name"] for r in revisions(writer, project)] == [None, "First full draft"]

    cleared = writer.patch(f"{article_path(project)}/revisions/1", json={"name": None})

    assert (cleared.status_code, cleared.json()["name"]) == (200, None)


def test_naming_a_version_changes_neither_its_document_nor_its_dates(
    writer: Browser, project: dict[str, Any], clock: SteppedClock
) -> None:
    before = writer.get(f"{article_path(project)}/revisions/1").json()
    clock.advance(hours=1)

    writer.patch(f"{article_path(project)}/revisions/1", json={"name": "Baseline"})

    after = writer.get(f"{article_path(project)}/revisions/1").json()
    assert after == {**before, "name": "Baseline"}


def test_a_refused_name_says_which_input_it_is_about(
    writer: Browser, project: dict[str, Any]
) -> None:
    response = writer.patch(f"{article_path(project)}/revisions/1", json={"name": "x" * 81})

    assert response.json() == {
        "detail": "A version name must be 1 to 80 characters long.",
        "field": "name",
    }


@pytest.mark.parametrize("body", [{}, {"name": ""}, {"name": "   "}, {"name": "x" * 81}])
def test_a_name_is_one_to_eighty_characters(
    writer: Browser, project: dict[str, Any], body: dict[str, object]
) -> None:
    assert writer.patch(f"{article_path(project)}/revisions/1", json=body).status_code == 422
    assert (
        writer.patch(f"{article_path(project)}/revisions/1", json={"name": "x" * 80}).status_code
        == 200
    )


# ---------------------------------------------------------------- restoring


def test_restoring_adds_a_new_head_with_the_old_document_and_keeps_history(
    writer: Browser, project: dict[str, Any], clock: SteppedClock
) -> None:
    clock.advance(minutes=5)

    response = writer.post(
        f"{article_path(project)}/revisions/1/restore",
        json={"base_etag": _etag(writer, project)},
    )

    assert response.status_code == 200
    restored = response.json()
    assert set(restored) == {"etag", "revision", "document", "article"}
    assert restored["document"] == ORIGINAL
    assert restored["revision"]["ordinal"] == 3
    assert (restored["revision"]["kind"], restored["revision"]["summary"]) == (
        "restored",
        "Restored revision 1",
    )
    assert restored["revision"]["is_head"] is True
    opened = open_document(writer, project)
    assert (opened["document"], opened["etag"]) == (ORIGINAL, restored["etag"])
    assert [(r["ordinal"], r["kind"], r["is_head"]) for r in revisions(writer, project)] == [
        (3, "restored", True),
        (2, "saved", False),
        (1, "created", False),
    ]
    assert _document(writer, project, 1) == ORIGINAL
    assert _document(writer, project, 2) == EDITED


def test_a_restored_document_has_the_etag_it_had_when_it_was_current(writer: Browser) -> None:
    project = create_project(writer, document=ORIGINAL)
    first_etag = _etag(writer, project)
    current = saved(writer, project, EDITED, first_etag)

    restored = writer.post(
        f"{article_path(project)}/revisions/1/restore", json={"base_etag": current["etag"]}
    ).json()

    assert restored["etag"] == first_etag


def test_restoring_over_a_change_from_elsewhere_is_refused_and_changes_nothing(
    writer: Browser, project: dict[str, Any]
) -> None:
    current = open_document(writer, project)

    response = writer.post(
        f"{article_path(project)}/revisions/1/restore", json={"base_etag": "what-this-tab-had"}
    )

    assert response.status_code == 409
    assert response.json()["current_etag"] == current["etag"]
    assert response.json()["current_revision"] == current["revision"]
    assert open_document(writer, project)["document"] == EDITED
    assert len(revisions(writer, project)) == 2


def test_restoring_can_be_forced_and_still_deletes_nothing(
    writer: Browser, project: dict[str, Any]
) -> None:
    response = writer.post(
        f"{article_path(project)}/revisions/1/restore",
        json={"base_etag": "what-this-tab-had", "force": True},
    )

    assert response.status_code == 200
    assert _document(writer, project, 2) == EDITED
    assert len(revisions(writer, project)) == 3


def test_a_restore_must_say_what_it_is_based_on(writer: Browser, project: dict[str, Any]) -> None:
    assert writer.post(f"{article_path(project)}/revisions/1/restore", json={}).status_code == 422


def test_the_article_title_follows_a_restored_document(writer: Browser) -> None:
    project = create_project(writer, document=doc(heading(1, "Before")))
    current = saved(writer, project, doc(heading(1, "After")), _etag(writer, project))

    writer.post(f"{article_path(project)}/revisions/1/restore", json={"base_etag": current["etag"]})

    assert open_document(writer, project)["article"]["title"] == "Before"


# ---------------------------------------------------------------- comparing


def test_a_revision_is_compared_with_the_head_unless_told_otherwise(
    writer: Browser, project: dict[str, Any]
) -> None:
    found = _diff(writer, project, 1)

    assert set(found) == {
        "revision",
        "against",
        "granularity",
        "identical",
        "only_formatting",
        "summary",
        "blocks",
    }
    assert (found["identical"], found["only_formatting"]) == (False, False)
    assert (found["revision"]["ordinal"], found["against"]["ordinal"]) == (1, 2)
    assert found["against"]["is_head"] is True
    assert found["granularity"] == "word"
    assert found["summary"] == {"words_added": 1, "words_removed": 1}
    assert _diff(writer, project, 1, against="head") == found
    assert _diff(writer, project, 1, against=2) == found


def test_a_revision_compared_with_itself_is_identical(
    writer: Browser, project: dict[str, Any]
) -> None:
    found = _diff(writer, project, 2, against=2)

    assert (found["identical"], found["only_formatting"]) == (True, False)
    assert {block["change"] for block in found["blocks"]} == {"unchanged"}


def test_a_heading_level_that_changed_alone_is_reported_as_only_formatting(
    writer: Browser, project: dict[str, Any]
) -> None:
    etag = _etag(writer, project)
    releveled = doc(
        heading(1, "Notes on a failed retrieval eval", level=2),
        EDITED["content"][1],
        EDITED["content"][2],
    )
    saved(writer, project, releveled, etag, checkpoint=True)

    found = _diff(writer, project, 2)

    assert (found["identical"], found["only_formatting"]) == (False, True)
    assert [(b["change"], b["format_changed"], b["level"]) for b in found["blocks"]] == [
        ("changed", True, 2),
        ("unchanged", False, None),
        ("unchanged", False, None),
    ]


def test_an_edit_is_a_changed_block_with_word_level_segments(
    writer: Browser, project: dict[str, Any]
) -> None:
    title, edited, untouched = _diff(writer, project, 1)["blocks"]

    assert title == {
        "change": "unchanged",
        "block_type": "heading",
        "block_id": block_id(1),
        "level": 1,
        "depth": 0,
        "format_changed": False,
        "coarse": False,
        "segments": [{"op": "equal", "text": "Notes on a failed retrieval eval"}],
    }
    assert edited == {
        "change": "changed",
        "block_type": "paragraph",
        "block_id": block_id(2),
        "level": None,
        "depth": 0,
        "format_changed": False,
        "coarse": False,
        "segments": [
            {"op": "equal", "text": "We moved the suite. "},
            {"op": "delete", "text": "6 "},
            {"op": "insert", "text": "9 "},
            {"op": "equal", "text": "of 10 tests passed."},
        ],
    }
    assert untouched["change"] == "unchanged"


def test_comparing_the_other_way_round_swaps_inserts_and_deletes(
    writer: Browser, project: dict[str, Any]
) -> None:
    found = _diff(writer, project, 2, against=1)

    assert (found["revision"]["ordinal"], found["against"]["ordinal"]) == (2, 1)
    assert {"op": "delete", "text": "9 "} in found["blocks"][1]["segments"]
    assert {"op": "insert", "text": "6 "} in found["blocks"][1]["segments"]


def test_inserted_deleted_and_moved_blocks_are_told_apart(writer: Browser) -> None:
    before = doc(
        paragraph(1, "one"), paragraph(2, "two"), paragraph(3, "three"), paragraph(4, "four")
    )
    after = doc(
        paragraph(4, "four"), paragraph(1, "one"), paragraph(5, "a new one"), paragraph(3, "three")
    )
    project = create_project(writer, document=before)
    saved(writer, project, after, _etag(writer, project))

    found = _diff(writer, project, 1)

    assert _changes(found) == [
        ("moved", block_id(4)),
        ("unchanged", block_id(1)),
        ("removed", block_id(2)),
        ("added", block_id(5)),
        ("unchanged", block_id(3)),
    ]
    assert found["summary"] == {"words_added": 3, "words_removed": 1}


def test_a_revision_compared_with_itself_has_no_changes(
    writer: Browser, project: dict[str, Any]
) -> None:
    found = _diff(writer, project, 2)

    assert {block["change"] for block in found["blocks"]} == {"unchanged"}
    assert found["summary"] == {"words_added": 0, "words_removed": 0}


@pytest.mark.parametrize("against", ["latest", "0", "-2", "1.5", ""])
def test_against_is_an_ordinal_or_head(
    writer: Browser, project: dict[str, Any], against: str
) -> None:
    response = writer.get(f"{article_path(project)}/revisions/1/diff", params={"against": against})

    assert response.status_code == 422


def test_comparing_with_a_revision_that_does_not_exist_is_not_found(
    writer: Browser, project: dict[str, Any]
) -> None:
    response = writer.get(f"{article_path(project)}/revisions/1/diff", params={"against": 9})

    assert (response.status_code, response.json()) == (404, {"detail": "No such revision."})


# ---------------------------------------------------------------- naming and saving at once


def _article_with_young_autosave(runtime: Runtime) -> tuple[str, str]:
    """An article whose head is an unnamed autosave: the one a save would replace."""
    with runtime.transaction() as session:
        owner = add_user(session, "writer")
        log = RevisionLog(session, runtime.blobs)
        _, article = ProjectLibrary(session, log, clock=runtime.clock).create(
            owner, title=None, prepared=prepare(ORIGINAL)
        )
        article_id, base = article.id, article.document_etag
    with runtime.transaction() as session:
        log = RevisionLog(session, runtime.blobs)
        DocumentSaver(session, log, clock=runtime.clock).save(
            session.get_one(Article, article_id), prepare(EDITED), base_etag=base
        )
    return article_id, prepare(EDITED).etag


def test_naming_takes_the_article_lock_before_it_reads_the_revision(runtime: Runtime) -> None:
    """On PostgreSQL the lock is what keeps a save from replacing a head while it is named.

    It is the weak kind (``FOR NO KEY UPDATE``): it serialises, and leaves rows that point
    at the article free to be written.
    """
    article_id, _ = _article_with_young_autosave(runtime)
    seen: list[str] = []

    def record(state: ORMExecuteState) -> None:
        if isinstance(state.statement, Select):
            sql = str(
                state.statement.compile(dialect=make_url("postgresql+psycopg://").get_dialect()())
            )
            seen.append(
                "lock" if "FOR NO KEY UPDATE" in sql else "revisions" if "revisions" in sql else ""
            )

    with runtime.transaction() as session:
        event.listen(session, "do_orm_execute", record)
        article = session.get_one(Article, article_id)
        RevisionLog(session, runtime.blobs).name(article, 2, "Good version")

    assert seen.index("lock") < seen.index("revisions")


def test_naming_a_head_and_saving_over_it_at_once_end_in_one_of_two_orders(
    runtime: Runtime,
) -> None:
    """Whichever gets the lock first: the name stays on the text it was given on.

    SQLite serialises every writer, so this shows the outcomes and not the race
    itself; the race exists only where writers do not exclude each other.
    """
    article_id, base = _article_with_young_autosave(runtime)
    naming_holds_the_lock, naming_may_commit = threading.Event(), threading.Event()

    def name_it() -> None:
        with runtime.transaction() as session:
            article = session.get_one(Article, article_id)
            RevisionLog(session, runtime.blobs).name(article, 2, "Good version")
            naming_holds_the_lock.set()
            naming_may_commit.wait(timeout=10)

    def save_over_it() -> None:
        with runtime.transaction() as session:
            article = session.get_one(Article, article_id)
            log = RevisionLog(session, runtime.blobs)
            DocumentSaver(session, log, clock=runtime.clock).save(
                article, prepare(OTHER), base_etag=base
            )

    namer = threading.Thread(target=name_it)
    saver = threading.Thread(target=save_over_it)
    namer.start()
    assert naming_holds_the_lock.wait(timeout=10)
    saver.start()
    time.sleep(0.3)
    naming_may_commit.set()
    namer.join(timeout=20)
    saver.join(timeout=20)

    with runtime.read_transaction() as session:
        log = RevisionLog(session, runtime.blobs)
        article = session.get_one(Article, article_id)
        named = log.get(article, 2)
        assert (named.name, log.document(named)) == ("Good version", EDITED)
        assert [r.ordinal for r in log.newest_first(article)] == [3, 2, 1]
