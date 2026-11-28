"""Saving a document: etags, conflicts, and which saves leave a revision."""

from __future__ import annotations

import threading
import time

import pytest
from sqlalchemy import func, select

from account_helpers import Browser, SteppedClock, add_user
from document_helpers import doc, heading, paragraph
from groundscribe.app.runtime import Runtime
from groundscribe.document import Document, canonical_bytes
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.projects.content import prepare
from groundscribe.projects.library import ProjectLibrary
from groundscribe.projects.models import Project, Revision
from groundscribe.projects.revisions import RevisionLog
from groundscribe.projects.saving import AUTOSAVE_WINDOW, Conflict, DocumentSaver, Saved
from groundscribe.storage.blob_store import content_hash
from project_helpers import create_project, open_document, revisions, save, saved

WINDOW_MINUTES = AUTOSAVE_WINDOW.total_seconds() / 60


def draft(text: str) -> Document:
    return doc(heading(1, "Draft"), paragraph(2, text))


@pytest.fixture
def project_id(writer: Browser) -> str:
    return str(create_project(writer)["id"])


@pytest.fixture
def etag(writer: Browser, project_id: str) -> str:
    return str(open_document(writer, project_id)["etag"])


def _kinds(writer: Browser, project_id: str) -> list[tuple[int, str]]:
    return [(r["ordinal"], r["kind"]) for r in reversed(revisions(writer, project_id))]


# ---------------------------------------------------------------- opening and saving


def test_opening_gives_the_document_its_etag_and_the_head_revision(
    writer: Browser, project_id: str
) -> None:
    opened = open_document(writer, project_id)

    assert set(opened) == {"project", "document", "etag", "revision"}
    assert opened["etag"] == content_hash(canonical_bytes(opened["document"]))
    assert opened["revision"] == {
        "ordinal": 1,
        "kind": "created",
        "name": None,
        "summary": "Project created",
        "word_count": 0,
        "created_at": opened["project"]["created_at"],
        "updated_at": opened["project"]["created_at"],
        "is_head": True,
    }


def test_a_save_stores_the_document_and_answers_with_the_new_etag(
    writer: Browser, project_id: str, etag: str, clock: SteppedClock
) -> None:
    clock.advance(minutes=3)

    answer = saved(writer, project_id, draft("6 of 10 tests passed."), etag)

    assert set(answer) == {"etag", "revision", "saved_at", "project"}
    assert answer["etag"] not in ("", etag)
    assert answer["revision"]["ordinal"] == 2
    assert (answer["revision"]["kind"], answer["revision"]["word_count"]) == ("autosave", 6)
    assert answer["saved_at"] == answer["revision"]["updated_at"]
    opened = open_document(writer, project_id)
    assert (opened["document"], opened["etag"]) == (draft("6 of 10 tests passed."), answer["etag"])
    assert opened["revision"] == answer["revision"]
    assert opened["project"]["updated_at"] == answer["saved_at"]


def test_the_etag_does_not_depend_on_the_order_of_the_json_keys(
    writer: Browser, project_id: str, etag: str
) -> None:
    block = {"type": "paragraph", "attrs": {"id": "b000000001"}}
    reordered = {"content": [{"attrs": {"id": "b000000001"}, "type": "paragraph"}], "type": "doc"}

    first = saved(writer, project_id, doc(block), etag)
    second = saved(writer, project_id, reordered, first["etag"])

    assert second == first


def test_saving_needs_no_model_and_no_worker(writer: Browser, project_id: str, etag: str) -> None:
    """Nothing here starts a job: the runtime in this test has no model and no worker."""
    assert save(writer, project_id, draft("Plain writing."), etag).status_code == 200


# ---------------------------------------------------------------- refusals


def test_a_document_that_does_not_validate_is_refused_and_nothing_is_stored(
    writer: Browser, project_id: str, etag: str
) -> None:
    broken = doc(paragraph(1, "fine"), {"type": "image", "attrs": {"src": "x"}})

    response = save(writer, project_id, broken, etag)

    assert response.status_code == 422
    assert response.json() == {
        "detail": (
            "The article contains a kind of content the editor does not have, "
            "'image' (doc.content[1])."
        )
    }
    assert open_document(writer, project_id)["etag"] == etag
    assert len(revisions(writer, project_id)) == 1


def test_a_document_over_the_size_limit_is_refused(
    writer: Browser, project_id: str, etag: str
) -> None:
    response = save(writer, project_id, doc(paragraph(1, "x" * (2 * 1024 * 1024))), etag)

    assert response.status_code == 422
    assert "too large" in response.json()["detail"]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"document": {"type": "doc"}},
        {"base_etag": "abc"},
        {"document": "text", "base_etag": "abc"},
        {"document": {"type": "doc"}, "base_etag": "abc", "checkpoint": "sometimes"},
    ],
)
def test_a_malformed_save_is_described_without_repeating_it(
    writer: Browser, project_id: str, body: dict[str, object]
) -> None:
    response = writer.put(f"/projects/{project_id}/document", json=body)

    assert response.status_code == 422
    assert all(set(problem) == {"loc", "msg", "type"} for problem in response.json()["detail"])


# ---------------------------------------------------------------- conflicts


def test_a_save_from_a_stale_document_is_refused_with_the_current_state(
    writer: Browser, project_id: str, etag: str
) -> None:
    current = saved(writer, project_id, draft("Saved in the other tab."), etag)

    response = save(writer, project_id, draft("Typed in this tab."), etag)

    assert response.status_code == 409
    assert response.json() == {
        "detail": (
            "This document was changed somewhere else since you opened it. Nothing was overwritten."
        ),
        "current_etag": current["etag"],
        "current_revision": current["revision"],
    }
    opened = open_document(writer, project_id)
    assert (opened["document"], opened["etag"]) == (
        draft("Saved in the other tab."),
        current["etag"],
    )
    assert len(revisions(writer, project_id)) == 2


def test_keeping_mine_saves_over_the_other_change_and_keeps_it_in_history(
    writer: Browser, project_id: str, etag: str, clock: SteppedClock
) -> None:
    saved(writer, project_id, draft("Saved in the other tab."), etag, checkpoint=True)
    clock.advance(minutes=1)

    kept = saved(writer, project_id, draft("Typed in this tab."), etag, force=True)

    assert kept["revision"]["ordinal"] == 3
    assert open_document(writer, project_id)["document"] == draft("Typed in this tab.")
    other = writer.get(f"/projects/{project_id}/revisions/2").json()
    assert other["document"] == draft("Saved in the other tab.")


def test_keeping_mine_never_replaces_the_other_tabs_autosave_in_place(
    writer: Browser, project_id: str, etag: str
) -> None:
    """The client sends the etag the 409 named, which is the current one."""
    other = saved(writer, project_id, draft("Autosaved in the other tab."), etag)

    kept = saved(writer, project_id, draft("Typed in this tab."), other["etag"], force=True)

    assert kept["revision"]["ordinal"] == 3
    assert _kinds(writer, project_id) == [(1, "created"), (2, "autosave"), (3, "autosave")]
    stored = writer.get(f"/projects/{project_id}/revisions/2").json()
    assert stored["document"] == draft("Autosaved in the other tab.")


def test_keeping_mine_with_the_stale_etag_never_replaces_the_other_tabs_autosave(
    writer: Browser, project_id: str, etag: str
) -> None:
    saved(writer, project_id, draft("Autosaved in the other tab."), etag)

    kept = saved(writer, project_id, draft("Typed in this tab."), etag, force=True)

    assert kept["revision"]["ordinal"] == 3
    assert _kinds(writer, project_id) == [(1, "created"), (2, "autosave"), (3, "autosave")]
    stored = writer.get(f"/projects/{project_id}/revisions/2").json()
    assert stored["document"] == draft("Autosaved in the other tab.")


def test_two_tabs_then_keep_mine_ends_with_three_revisions_and_both_texts(
    writer: Browser, project_id: str, etag: str
) -> None:
    """Tab B autosaves, tab A is refused, then A presses "Keep mine" with the 409's etag."""
    saved(writer, project_id, draft("Tab B."), etag)
    refused = save(writer, project_id, draft("Tab A."), etag)
    assert refused.status_code == 409

    kept = saved(writer, project_id, draft("Tab A."), refused.json()["current_etag"], force=True)

    assert kept["revision"]["ordinal"] == 3
    assert [r["ordinal"] for r in revisions(writer, project_id)] == [3, 2, 1]
    assert writer.get(f"/projects/{project_id}/revisions/2").json()["document"] == draft("Tab B.")
    assert open_document(writer, project_id)["document"] == draft("Tab A.")


def test_a_stale_save_of_what_is_already_stored_is_not_a_conflict(
    writer: Browser, project_id: str, etag: str
) -> None:
    current = saved(writer, project_id, draft("The same words."), etag)

    again = saved(writer, project_id, draft("The same words."), etag)

    assert again == current


# ---------------------------------------------------------------- identical content


def test_saving_identical_content_adds_no_revision(
    writer: Browser, project_id: str, etag: str, clock: SteppedClock
) -> None:
    first = saved(writer, project_id, draft("Unchanged."), etag)
    clock.advance(minutes=30)

    second = saved(writer, project_id, draft("Unchanged."), first["etag"])

    assert second == first
    assert len(revisions(writer, project_id)) == 2
    assert open_document(writer, project_id)["project"]["updated_at"] == first["saved_at"]


# ---------------------------------------------------------------- autosave coalescing


def test_autosaves_inside_the_window_update_one_revision_in_place(
    writer: Browser, project_id: str, etag: str, clock: SteppedClock, runtime: Runtime
) -> None:
    first = saved(writer, project_id, draft("One."), etag)
    clock.advance(minutes=WINDOW_MINUTES - 1)

    second = saved(writer, project_id, draft("One. Two."), first["etag"])

    assert second["revision"]["ordinal"] == first["revision"]["ordinal"] == 2
    assert second["revision"]["created_at"] == first["revision"]["created_at"]
    assert second["revision"]["updated_at"] > first["revision"]["updated_at"]
    assert second["revision"]["word_count"] == 3
    assert second["etag"] != first["etag"]
    assert _kinds(writer, project_id) == [(1, "created"), (2, "autosave")]
    assert writer.get(f"/projects/{project_id}/revisions/2").json()["document"] == draft(
        "One. Two."
    )
    with runtime.read_transaction() as session:
        # The replaced document's snapshot row went with it: one row per revision.
        assert session.execute(select(func.count()).select_from(ArtifactSnapshot)).scalar() == 2


def test_the_window_runs_from_when_the_revision_was_created_not_last_updated(
    writer: Browser, project_id: str, etag: str, clock: SteppedClock
) -> None:
    """Otherwise steady typing would keep one revision alive for hours."""
    current = saved(writer, project_id, draft("Minute 0."), etag)
    clock.advance(minutes=WINDOW_MINUTES - 1)
    current = saved(writer, project_id, draft("Minute 9."), current["etag"])
    clock.advance(minutes=1)

    after = saved(writer, project_id, draft("Minute 10."), current["etag"])

    assert after["revision"]["ordinal"] == 3
    assert _kinds(writer, project_id) == [(1, "created"), (2, "autosave"), (3, "autosave")]
    assert writer.get(f"/projects/{project_id}/revisions/2").json()["document"] == draft(
        "Minute 9."
    )


def test_the_first_autosave_never_overwrites_the_revision_the_project_began_with(
    writer: Browser,
) -> None:
    project = create_project(writer, document=draft("The pasted draft."))
    etag = open_document(writer, project["id"])["etag"]

    saved(writer, project["id"], draft("Edited."), etag)

    assert _kinds(writer, project["id"]) == [(1, "created"), (2, "autosave")]
    assert writer.get(f"/projects/{project['id']}/revisions/1").json()["document"] == draft(
        "The pasted draft."
    )


def test_pressing_save_always_leaves_a_saved_revision(
    writer: Browser, project_id: str, etag: str
) -> None:
    autosaved = saved(writer, project_id, draft("Typing."), etag)

    checkpoint = saved(
        writer, project_id, draft("Typing. Done."), autosaved["etag"], checkpoint=True
    )

    assert (checkpoint["revision"]["ordinal"], checkpoint["revision"]["kind"]) == (3, "saved")
    assert _kinds(writer, project_id) == [(1, "created"), (2, "autosave"), (3, "saved")]


def test_an_autosave_never_updates_a_saved_revision_in_place(
    writer: Browser, project_id: str, etag: str
) -> None:
    checkpoint = saved(writer, project_id, draft("Saved on purpose."), etag, checkpoint=True)

    saved(writer, project_id, draft("Saved on purpose. And more."), checkpoint["etag"])

    assert _kinds(writer, project_id) == [(1, "created"), (2, "saved"), (3, "autosave")]
    assert writer.get(f"/projects/{project_id}/revisions/2").json()["document"] == draft(
        "Saved on purpose."
    )


def test_an_autosave_never_updates_a_named_revision_in_place(
    writer: Browser, project_id: str, etag: str
) -> None:
    autosaved = saved(writer, project_id, draft("First full draft."), etag)
    writer.patch(f"/projects/{project_id}/revisions/2", json={"name": "First full draft"})

    saved(writer, project_id, draft("First full draft. Then more."), autosaved["etag"])

    assert _kinds(writer, project_id) == [(1, "created"), (2, "autosave"), (3, "autosave")]
    assert writer.get(f"/projects/{project_id}/revisions/2").json()["document"] == draft(
        "First full draft."
    )


def test_an_autosave_never_updates_a_restored_revision_in_place(
    writer: Browser, project_id: str, etag: str
) -> None:
    current = saved(writer, project_id, draft("Changed."), etag, checkpoint=True)
    restored = writer.post(
        f"/projects/{project_id}/revisions/1/restore", json={"base_etag": current["etag"]}
    ).json()

    saved(writer, project_id, draft("Writing on."), restored["etag"])

    assert _kinds(writer, project_id) == [
        (1, "created"),
        (2, "saved"),
        (3, "restored"),
        (4, "autosave"),
    ]


def test_pressing_save_on_text_already_autosaved_marks_that_revision_saved(
    writer: Browser, project_id: str, etag: str, clock: SteppedClock
) -> None:
    autosaved = saved(writer, project_id, draft("Done."), etag)

    checkpoint = saved(writer, project_id, draft("Done."), autosaved["etag"], checkpoint=True)

    assert checkpoint["etag"] == autosaved["etag"]
    assert _kinds(writer, project_id) == [(1, "created"), (2, "saved")]
    clock.advance(minutes=1)
    saved(writer, project_id, draft("Done. More."), checkpoint["etag"])
    assert _kinds(writer, project_id) == [(1, "created"), (2, "saved"), (3, "autosave")]


def test_pressing_save_on_an_unchanged_new_project_changes_nothing(
    writer: Browser, project_id: str, etag: str
) -> None:
    document = open_document(writer, project_id)["document"]

    saved(writer, project_id, document, etag, checkpoint=True)

    assert _kinds(writer, project_id) == [(1, "created")]


# ---------------------------------------------------------------- concurrency


def test_two_saves_from_the_same_base_run_one_after_the_other(runtime: Runtime) -> None:
    """Two connections save at once: the second waits, then sees what the first wrote."""
    with runtime.transaction() as session:
        owner = add_user(session, "writer")
        log = RevisionLog(session, runtime.blobs)
        project = ProjectLibrary(session, log, clock=runtime.clock).create(
            owner, title=None, prepared=prepare(draft("Start."))
        )
        project_id, base = project.id, project.document_etag
    first_has_written, first_may_commit = threading.Event(), threading.Event()
    outcomes: dict[str, Saved | Conflict] = {}

    def save_from(tab: str) -> None:
        with runtime.transaction() as session:
            saver = DocumentSaver(session, RevisionLog(session, runtime.blobs), clock=runtime.clock)
            mine = session.get_one(Project, project_id)
            outcomes[tab] = saver.save(mine, prepare(draft(f"From {tab}.")), base_etag=base)
            if tab == "first":
                first_has_written.set()
                first_may_commit.wait(timeout=10)

    tabs = [threading.Thread(target=save_from, args=(tab,)) for tab in ("first", "second")]
    tabs[0].start()
    assert first_has_written.wait(timeout=10)
    tabs[1].start()
    # Long enough for the second to reach the lock the first still holds.
    time.sleep(0.3)
    assert "second" not in outcomes
    first_may_commit.set()
    for tab in tabs:
        tab.join(timeout=20)

    first, second = outcomes["first"], outcomes["second"]
    assert isinstance(first, Saved)
    assert isinstance(second, Conflict)
    assert second.current_etag == first.etag
    with runtime.read_transaction() as session:
        ordinals = session.execute(select(Revision.ordinal).order_by(Revision.ordinal)).scalars()
        assert list(ordinals) == [1, 2]
