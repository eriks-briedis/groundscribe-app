"""A source tells its watcher when it is read, deleted, or no longer evidence."""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from account_helpers import Browser
from groundscribe.app.runtime import Runtime
from groundscribe.projects.models import Project
from groundscribe.sources.enums import SourceRole
from groundscribe.sources.library import SourceLibrary
from groundscribe.sources.models import Source, SourceRevision
from project_helpers import create_project
from source_helpers import read_sources, replace, uploaded

NOTES = b"Suite: retrieval-v2. 6 of 10 tests passed."


class Recording:
    """A watcher that writes down what it is told, as it sees the revision then."""

    def __init__(self) -> None:
        self.told: list[tuple[str, str]] = []

    def revision_read(self, session: Session, revision: SourceRevision) -> None:
        self.told.append(("read", f"{revision.ordinal} {revision.status.value}"))

    def removed(self, session: Session, source: Source) -> None:
        self.told.append(("removed", source.name))

    def became_draft(self, session: Session, source: Source) -> None:
        self.told.append(("draft", source.name))

    def became_source(self, session: Session, source: Source) -> None:
        self.told.append(("source", source.name))


def test_a_revision_that_was_read_or_has_no_text_is_announced_as_the_reading_ends(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES)
    watcher = Recording()

    read_sources(runtime, watcher=watcher)
    replace(writer, project["id"], added["id"], "eval-run-notes.md", b"  ")
    read_sources(runtime, watcher=watcher)

    assert watcher.told == [("read", "1 ready"), ("read", "2 unreadable")]


def test_a_revision_whose_reader_broke_is_not_announced(
    writer: Browser, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(_name: str, _data: bytes) -> None:
        raise RuntimeError("parser fault")

    monkeypatch.setattr("groundscribe.sources.extraction_job.extract", explode)
    uploaded(writer, create_project(writer)["id"], "eval-run-notes.md", NOTES)
    watcher = Recording()

    read_sources(runtime, watcher=watcher)

    assert watcher.told == []


def test_a_source_that_is_deleted_or_changes_its_role_is_announced_by_the_library(
    writer: Browser, runtime: Runtime
) -> None:
    project_id = create_project(writer)["id"]
    kept = uploaded(writer, project_id, "eval-run-notes.md", NOTES)
    gone = uploaded(writer, project_id, "retrieval-results.csv", b"suite,passed\nv2,6\n")
    watcher = Recording()

    with runtime.transaction() as session:
        library = SourceLibrary(session, runtime.blobs, clock=runtime.clock, watcher=watcher)
        project = session.get_one(Project, project_id)
        notes = library.get(project, kept["id"])
        library.update(notes, name="run-notes.md", role=SourceRole.SOURCE)
        library.update(notes, name=None, role=SourceRole.DRAFT)
        library.update(notes, name=None, role=SourceRole.DRAFT)
        library.update(notes, name=None, role=SourceRole.SOURCE)
        library.delete(project, library.get(project, gone["id"]))

    assert watcher.told == [
        ("draft", "run-notes.md"),
        ("source", "run-notes.md"),
        ("removed", "retrieval-results.csv"),
    ]


def test_without_a_watcher_a_source_changes_as_it_always_did(
    writer: Browser, runtime: Runtime
) -> None:
    project_id = create_project(writer)["id"]
    added = uploaded(writer, project_id, "eval-run-notes.md", NOTES)

    with runtime.transaction() as session:
        library = SourceLibrary(session, runtime.blobs, clock=runtime.clock)
        project = session.get_one(Project, project_id)
        notes = library.get(project, added["id"])
        library.update(notes, name=None, role=SourceRole.DRAFT)
        library.delete(project, notes)

    assert writer.get(f"/projects/{project_id}/sources").json() == []
