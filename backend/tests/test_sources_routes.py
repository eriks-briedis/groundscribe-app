"""Sources over HTTP: add, list, read, change, delete, and whose they are."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from sqlalchemy import event, func, select

from account_helpers import WRITER_TWO_PASSWORD, Browser, SteppedClock, enrol
from claim_helpers import Article, passage, two_claims
from document_helpers import doc, heading, origin_of, table
from groundscribe.app.runtime import Runtime
from groundscribe.claims.enums import CheckOutcome
from groundscribe.document import Document
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.projects.models import Project
from groundscribe.sources.models import Source, SourceRevision, SourceSegment
from project_helpers import create_article, create_project, saved
from source_helpers import (
    pasted,
    read_sources,
    replace,
    segments,
    source,
    sources,
    upload,
    uploaded,
)

NOTES = "# Run\n\nSuite: retrieval-v2. 6 of 10 tests passed.\n\nOld index: 7 of 10.\n"


def _count(runtime: Runtime, model: type) -> int:
    with runtime.read_transaction() as session:
        return session.execute(select(func.count()).select_from(model)).scalar_one()


# ---------------------------------------------------------------- adding


def test_a_new_source_is_stored_at_once_and_waits_for_its_text_to_be_read(
    writer: Browser,
) -> None:
    project = create_project(writer)

    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())

    assert set(added) == {
        "id",
        "name",
        "origin",
        "media_type",
        "role",
        "created_at",
        "updated_at",
        "revision",
    }
    assert (added["name"], added["media_type"], added["role"]) == (
        "eval-run-notes.md",
        "text/markdown",
        "source",
    )
    revision = added["revision"]
    assert set(revision) == {
        "ordinal",
        "status",
        "status_detail",
        "locator_kind",
        "segment_count",
        "char_count",
        "size_bytes",
        "content_hash",
        "created_at",
        "extracted_at",
        "job_id",
        "origin_revision",
        "origin_author",
        "origin_recorded_at",
    }
    assert (added["origin"], revision["origin_revision"]) == (None, None)
    assert (revision["ordinal"], revision["status"], revision["size_bytes"]) == (
        1,
        "processing",
        len(NOTES),
    )
    assert (revision["segment_count"], revision["extracted_at"]) == (0, None)
    assert revision["job_id"] is not None
    assert writer.get(f"/jobs/{revision['job_id']}").json()["status"] == "pending"


def test_once_read_a_source_is_ready_and_has_no_job_to_follow(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())
    clock.advance(minutes=1)

    read_sources(runtime)

    (listed,) = sources(writer, project["id"])
    revision = listed["revision"]
    assert (revision["status"], revision["status_detail"], revision["locator_kind"]) == (
        "ready",
        None,
        "line",
    )
    assert (revision["segment_count"], revision["char_count"]) == (3, len(NOTES))
    assert revision["job_id"] is None
    assert revision["extracted_at"] > added["created_at"]


def test_the_list_is_oldest_first(writer: Browser, clock: SteppedClock) -> None:
    project = create_project(writer)
    names = ["eval-run-notes.md", "retrieval-results.csv", "design-doc.pdf"]
    for name in names:
        uploaded(writer, project["id"], name, b"x")
        clock.advance(minutes=1)

    assert [listed["name"] for listed in sources(writer, project["id"])] == names


def test_a_project_with_no_sources_lists_none(writer: Browser) -> None:
    assert sources(writer, create_project(writer)["id"]) == []


def test_pasted_text_is_kept_as_markdown_under_its_title(writer: Browser, runtime: Runtime) -> None:
    project = create_project(writer)

    added = pasted(writer, project["id"], "Call with the data team", NOTES, role="draft")
    read_sources(runtime)

    assert (added["name"], added["media_type"], added["role"]) == (
        "Call with the data team",
        "text/markdown",
        "draft",
    )
    page = segments(writer, project["id"], added["id"])
    assert [(s["kind"], s["locator"]) for s in page["segments"]] == [
        ("heading", {"line_start": 1, "line_end": 1}),
        ("paragraph", {"line_start": 3, "line_end": 3}),
        ("paragraph", {"line_start": 5, "line_end": 5}),
    ]
    original = writer.get(f"/projects/{project['id']}/sources/{added['id']}/revisions/1/original")
    assert original.content == NOTES.encode()


@pytest.mark.parametrize(
    ("body", "field", "message"),
    [
        ({"name": "", "text": "x"}, "name", "The name must be 1 to 200 characters long."),
        ({"name": "  ", "text": "x"}, "name", "The name must be 1 to 200 characters long."),
        ({"name": "n" * 201, "text": "x"}, "name", "The name must be 1 to 200 characters long."),
        ({"name": "n", "text": ""}, "text", "Paste some text first."),
        (
            {"name": "n", "text": "x" * 2_000_001},
            "text",
            "Pasted text can be up to 2,000,000 characters long.",
        ),
    ],
)
def test_pasted_text_needs_a_title_and_some_text_within_the_limit(
    writer: Browser, body: dict[str, str], field: str, message: str
) -> None:
    project = create_project(writer)

    response = writer.post(f"/projects/{project['id']}/sources/text", json=body)

    assert (response.status_code, response.json()) == (422, {"detail": message, "field": field})
    assert sources(writer, project["id"]) == []


def test_pasted_text_that_is_exactly_the_limit_is_accepted(writer: Browser) -> None:
    project = create_project(writer)

    added = pasted(writer, project["id"], "Long notes", "x" * 2_000_000)

    assert added["revision"]["size_bytes"] == 2_000_000


def test_pasted_text_with_a_lone_surrogate_is_stored_with_a_replacement(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    response = writer.post(
        f"/projects/{project['id']}/sources/text",
        content=b'{"name": "n", "text": "six \\ud800 of ten"}',
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 201

    read_sources(runtime)

    added = response.json()
    text = writer.get(f"/projects/{project['id']}/sources/{added['id']}/revisions/1/text").json()
    assert text["text"] == "six ? of ten"


# ---------------------------------------------------------------- reading one


def test_a_source_is_shown_with_every_revision_newest_first(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())
    read_sources(runtime)
    replace(writer, project["id"], added["id"], "eval-run-notes.md", b"Suite: v3.")

    detail = source(writer, project["id"], added["id"])

    assert [revision["ordinal"] for revision in detail["revisions"]] == [2, 1]
    assert detail["revision"] == detail["revisions"][0]
    assert [revision["status"] for revision in detail["revisions"]] == ["processing", "ready"]


def test_a_source_can_be_renamed_and_changed_between_evidence_and_draft(
    writer: Browser, clock: SteppedClock
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "old-draft.docx", b"x")
    clock.advance(minutes=1)
    base = f"/projects/{project['id']}/sources/{added['id']}"

    renamed = writer.patch(base, json={"name": "  My old draft  "}).json()
    redrafted = writer.patch(base, json={"role": "draft"}).json()
    unchanged = writer.patch(base, json={}).json()

    assert renamed["name"] == "My old draft"
    assert (redrafted["name"], redrafted["role"]) == ("My old draft", "draft")
    assert unchanged["role"] == "draft"
    assert redrafted["updated_at"] > added["updated_at"]
    assert redrafted["revision"] == added["revision"]


@pytest.mark.parametrize("body", [{"name": ""}, {"name": "n" * 201}])
def test_a_source_needs_a_usable_name(writer: Browser, body: dict[str, str]) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", b"x")

    response = writer.patch(f"/projects/{project['id']}/sources/{added['id']}", json=body)

    assert response.status_code == 422
    assert response.json()["field"] == "name"
    assert sources(writer, project["id"])[0]["name"] == "eval-run-notes.md"


def test_a_role_that_is_neither_source_nor_draft_is_refused(writer: Browser) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", b"x")

    assert (
        writer.patch(
            f"/projects/{project['id']}/sources/{added['id']}", json={"role": "evidence"}
        ).status_code
        == 422
    )


def test_a_rename_that_does_not_change_the_file_keeps_its_original_name_for_download(
    writer: Browser,
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", b"x")
    base = f"/projects/{project['id']}/sources/{added['id']}"
    writer.patch(base, json={"name": "Notes"})

    download = writer.get(f"{base}/revisions/1/original")

    assert 'filename="eval-run-notes.md"' in download.headers["content-disposition"]


# ---------------------------------------------------------------- segments


def _numbered_notes(count: int) -> bytes:
    return "".join(f"Paragraph {n}.\n\n" for n in range(count)).encode()


def test_segments_come_in_pages_with_the_total(writer: Browser, runtime: Runtime) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", _numbered_notes(25))
    read_sources(runtime)

    first = segments(writer, project["id"], added["id"], limit=10)
    second = segments(writer, project["id"], added["id"], offset=10, limit=10)
    last = segments(writer, project["id"], added["id"], offset=20, limit=10)
    beyond = segments(writer, project["id"], added["id"], offset=99)

    assert first["total"] == 25
    assert [s["ordinal"] for s in first["segments"]] == list(range(10))
    assert [s["ordinal"] for s in second["segments"]] == list(range(10, 20))
    assert [s["ordinal"] for s in last["segments"]] == list(range(20, 25))
    assert beyond == {"total": 25, "segments": []}
    assert set(first["segments"][0]) == {
        "ordinal",
        "kind",
        "text",
        "locator",
        "char_start",
        "char_end",
    }


def test_a_page_can_be_centred_on_one_segment(writer: Browser, runtime: Runtime) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", _numbered_notes(25))
    read_sources(runtime)

    middle = segments(writer, project["id"], added["id"], around=12, limit=6)
    start = segments(writer, project["id"], added["id"], around=1, limit=6)
    end = segments(writer, project["id"], added["id"], around=24, limit=6)

    assert [s["ordinal"] for s in middle["segments"]] == [9, 10, 11, 12, 13, 14]
    assert [s["ordinal"] for s in start["segments"]] == [0, 1, 2, 3, 4, 5]
    assert [s["ordinal"] for s in end["segments"]] == [21, 22, 23, 24]


def test_the_page_before_a_segment_is_the_segments_just_ahead_of_it_in_order(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", _numbered_notes(25))
    read_sources(runtime)

    middle = segments(writer, project["id"], added["id"], before=12, limit=5)
    near_the_start = segments(writer, project["id"], added["id"], before=3, limit=5)
    at_the_start = segments(writer, project["id"], added["id"], before=0, limit=5)
    past_the_end = segments(writer, project["id"], added["id"], before=99, limit=3)

    assert [s["ordinal"] for s in middle["segments"]] == [7, 8, 9, 10, 11]
    assert [s["ordinal"] for s in near_the_start["segments"]] == [0, 1, 2]
    assert at_the_start == {"total": 25, "segments": []}
    assert [s["ordinal"] for s in past_the_end["segments"]] == [22, 23, 24]
    assert set(middle["segments"][0]) == set(
        segments(writer, project["id"], added["id"])["segments"][0]
    )


def test_reading_backwards_page_by_page_meets_every_segment_once(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", _numbered_notes(25))
    read_sources(runtime)
    seen: list[int] = []

    before = 25
    while True:
        page = segments(writer, project["id"], added["id"], before=before, limit=10)["segments"]
        if not page:
            break
        seen = [s["ordinal"] for s in page] + seen
        before = page[0]["ordinal"]

    assert seen == list(range(25))


@pytest.mark.parametrize("other", ["around=4", "offset=2"])
def test_before_cannot_be_combined_with_another_way_of_choosing_a_page(
    writer: Browser, other: str
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", b"x")

    response = writer.get(
        f"/projects/{project['id']}/sources/{added['id']}/revisions/1/segments?before=5&{other}"
    )

    assert response.status_code == 422
    assert response.json()["field"] == "before"


def test_the_default_page_holds_two_hundred_segments(writer: Browser, runtime: Runtime) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", _numbered_notes(250))
    read_sources(runtime)

    assert len(segments(writer, project["id"], added["id"])["segments"]) == 200


@pytest.mark.parametrize(
    "query", ["limit=0", "limit=1001", "offset=-1", "around=-1", "before=-1", "limit=x"]
)
def test_a_page_outside_the_bounds_is_refused(writer: Browser, query: str) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", b"x")

    response = writer.get(
        f"/projects/{project['id']}/sources/{added['id']}/revisions/1/segments?{query}"
    )

    assert response.status_code == 422


def test_segments_of_a_revision_still_being_read_are_none(writer: Browser) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())

    assert segments(writer, project["id"], added["id"]) == {"total": 0, "segments": []}


# ---------------------------------------------------------------- the text


def test_the_whole_text_is_what_segment_offsets_point_into(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    added = uploaded(
        writer, project["id"], "eval-run-notes.md", NOTES.replace("\n", "\r\n").encode()
    )
    read_sources(runtime)
    base = f"/projects/{project['id']}/sources/{added['id']}/revisions/1"

    text = writer.get(f"{base}/text").json()

    assert text == {"text": NOTES, "locator_kind": "line", "char_count": len(NOTES)}
    for segment in segments(writer, project["id"], added["id"])["segments"]:
        assert text["text"][segment["char_start"] : segment["char_end"]] == segment["text"]


def test_the_text_of_a_draft_can_be_fetched_to_open_it_in_the_editor(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    added = pasted(writer, project["id"], "Old draft", NOTES, role="draft")
    read_sources(runtime)

    text = writer.get(f"/projects/{project['id']}/sources/{added['id']}/revisions/1/text")

    assert text.json()["text"] == NOTES


def test_text_is_refused_while_the_file_is_still_being_read(writer: Browser) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())

    response = writer.get(f"/projects/{project['id']}/sources/{added['id']}/revisions/1/text")

    assert (response.status_code, response.json()) == (
        409,
        {"detail": "This revision has no text to give: it has not been read."},
    )


def test_text_is_refused_for_a_file_that_could_not_be_read(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "whiteboard-photo.png", b"\x89PNG")
    read_sources(runtime)

    response = writer.get(f"/projects/{project['id']}/sources/{added['id']}/revisions/1/text")

    assert response.status_code == 409


# ---------------------------------------------------------------- the original


def test_a_kind_of_file_that_is_not_read_is_kept_and_downloads_byte_for_byte(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    photo = bytes(range(256)) * 40
    added = uploaded(writer, project["id"], "whiteboard-photo.png", photo)
    read_sources(runtime)

    (listed,) = sources(writer, project["id"])
    download = writer.get(f"/projects/{project['id']}/sources/{added['id']}/revisions/1/original")

    assert listed["revision"]["status"] == "unreadable"
    assert listed["revision"]["status_detail"] == (
        "This kind of file cannot be read as text. The original is kept and can be cited by hand."
    )
    assert (listed["revision"]["locator_kind"], listed["revision"]["segment_count"]) == ("none", 0)
    assert (listed["media_type"], listed["revision"]["size_bytes"]) == (
        "application/octet-stream",
        len(photo),
    )
    assert download.status_code == 200
    assert download.content == photo


def test_the_original_is_always_an_attachment_and_never_shown_by_the_browser(
    writer: Browser,
) -> None:
    project = create_project(writer)
    page = b"<html><script>alert(1)</script></html>"
    added = uploaded(writer, project["id"], "page.html", page, content_type="text/html")

    download = writer.get(f"/projects/{project['id']}/sources/{added['id']}/revisions/1/original")

    assert download.content == page
    assert download.headers["content-type"] == "application/octet-stream"
    assert download.headers["content-disposition"].startswith("attachment;")
    assert download.headers["x-content-type-options"] == "nosniff"


def test_an_earlier_revisions_original_is_still_the_file_that_was_added(
    writer: Browser,
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", b"first")
    replace(writer, project["id"], added["id"], "eval-run-notes-v2.md", b"second")
    base = f"/projects/{project['id']}/sources/{added['id']}/revisions"

    assert writer.get(f"{base}/1/original").content == b"first"
    assert writer.get(f"{base}/2/original").content == b"second"
    assert (
        'filename="eval-run-notes-v2.md"'
        in writer.get(f"{base}/2/original").headers["content-disposition"]
    )


# ---------------------------------------------------------------- deleting


def test_deleting_a_source_removes_its_revisions_segments_and_stored_rows(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    doomed = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())
    read_sources(runtime)
    replace(writer, project["id"], doomed["id"], "eval-run-notes.md", b"Suite: v3.")
    read_sources(runtime)
    kept = uploaded(writer, project["id"], "retrieval-results.csv", b"a,b\n1,2\n")
    read_sources(runtime)
    assert _count(runtime, SourceRevision) == 3
    snapshots = _count(runtime, ArtifactSnapshot)

    response = writer.delete(f"/projects/{project['id']}/sources/{doomed['id']}")

    assert (response.status_code, response.content) == (204, b"")
    assert [listed["id"] for listed in sources(writer, project["id"])] == [kept["id"]]
    assert _count(runtime, Source) == 1
    assert _count(runtime, SourceRevision) == 1
    assert _count(runtime, SourceSegment) == 2
    # Two revisions' bytes and text are gone; the project's own revision stays.
    assert _count(runtime, ArtifactSnapshot) == snapshots - 4
    assert writer.get(f"/projects/{project['id']}/sources/{doomed['id']}").status_code == 404


def test_deleting_a_project_deletes_its_sources_revisions_and_segments(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    doomed = create_project(writer)
    kept = create_project(writer)
    for project in (doomed, kept):
        uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())
        clock.advance(minutes=1)
        uploaded(writer, project["id"], "retrieval-results.csv", b"a,b\n1,2\n")
        clock.advance(minutes=1)
    read_sources(runtime)
    assert _count(runtime, Source) == 4

    assert writer.delete(f"/projects/{doomed['id']}").status_code == 204

    assert _count(runtime, Project) == 1
    assert _count(runtime, Source) == 2
    assert _count(runtime, SourceRevision) == 2
    assert _count(runtime, SourceSegment) == 5
    # The kept project's own revision, and its two sources' bytes and text.
    assert _count(runtime, ArtifactSnapshot) == 5
    assert [listed["name"] for listed in sources(writer, kept["id"])] == [
        "eval-run-notes.md",
        "retrieval-results.csv",
    ]


# ---------------------------------------------------------------- the articles that rest on one

#: A source with one table, for an article to copy.
TABLE_NOTES = b"6 of 10 tests passed.\n\n| test | passed |\n| --- | --- |\n| Q1 | yes |\n"


def _copying(source_id: str, title: str = "Copied results") -> Document:
    """A document with a table copied from the first table of the source."""
    linked = origin_of(source_id, 1, ["test", "passed"], [1])
    return doc(
        heading(1, title),
        table(1, ["Test", "Passed"], ["Q1", "yes"], origin=linked),
    )


def test_a_new_source_is_used_by_no_article(writer: Browser, runtime: Runtime) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())
    read_sources(runtime)

    assert "used_by" not in added
    assert source(writer, project["id"], added["id"])["used_by"] == []


def test_a_source_is_used_by_the_articles_with_a_claim_linked_to_one_of_its_passages(
    writer: Browser, runtime: Runtime
) -> None:
    linking = Article(writer, runtime, two_claims())
    other = create_article(writer, linking.project, document=two_claims())
    bystander = create_article(writer, linking.project, title="Not resting on it")
    found = linking.add_source()
    assert linking.attach(**passage(found, 1)).status_code == 201

    shown = source(writer, linking.project_id, found["id"])

    assert shown["used_by"] == [{"id": linking.id, "title": linking.project["article"]["title"]}]
    assert "used_by" not in sources(writer, linking.project_id)[0]
    assert other["id"] not in {used["id"] for used in shown["used_by"]}
    assert bystander["id"] not in {used["id"] for used in shown["used_by"]}


def test_a_source_is_used_by_the_articles_with_a_table_copied_from_it(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer, title="Eval notes")
    copying = create_article(writer, project, title="Results")
    created = uploaded(writer, project["id"], "eval-run-notes.md", TABLE_NOTES)
    read_sources(runtime)
    opened = writer.get(f"/projects/{project['id']}/articles/{copying['id']}/document").json()
    saved(
        writer,
        project,
        _copying(created["id"]),
        opened["etag"],
        article=copying,
    )

    shown = source(writer, project["id"], created["id"])

    assert [used["id"] for used in shown["used_by"]] == [copying["id"]]
    assert shown["used_by"][0]["title"] == "Results"


def test_a_source_names_every_article_that_rests_on_it_once(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer, title="Eval notes", document=two_claims())
    copying = create_article(writer, project, title="Results")
    created = uploaded(writer, project["id"], "eval-run-notes.md", TABLE_NOTES)
    read_sources(runtime)
    opened = writer.get(f"/projects/{project['id']}/articles/{copying['id']}/document").json()
    saved(writer, project, _copying(created["id"]), opened["etag"], article=copying)
    first = project["article"]
    found = source(writer, project["id"], created["id"])
    attached = writer.post(
        f"/projects/{project['id']}/articles/{first['id']}/claims/claim00001/evidence",
        json=passage(found, 1),
    )
    assert attached.status_code == 201, attached.text

    shown = source(writer, project["id"], created["id"])

    assert sorted(used["id"] for used in shown["used_by"]) == sorted([first["id"], copying["id"]])


def test_deleting_a_source_that_articles_rest_on_is_allowed_and_asks_for_a_recheck(
    writer: Browser, runtime: Runtime
) -> None:
    article = Article(writer, runtime, two_claims())
    found = article.add_source()
    assert article.attach(**passage(found, 1)).status_code == 201
    article.check(CheckOutcome.EVIDENCE_LINKED)
    assert article.state() == "evidence_linked"

    response = writer.delete(f"/projects/{article.project_id}/sources/{found['id']}")

    assert (response.status_code, response.content) == (204, b"")
    assert article.state() == "needs_rechecking"
    assert writer.get(f"/projects/{article.project_id}/sources/{found['id']}").status_code == 404


# ---------------------------------------------------------------- the project's count


def test_a_project_counts_its_sources_of_either_role_and_in_any_state(
    writer: Browser, runtime: Runtime
) -> None:
    busy = create_project(writer, title="Busy")
    empty = create_project(writer, title="Empty")
    uploaded(writer, busy["id"], "eval-run-notes.md", NOTES.encode())
    read_sources(runtime)
    uploaded(writer, busy["id"], "old-draft.docx", b"x", role="draft")
    uploaded(writer, busy["id"], "whiteboard-photo.png", b"\x89PNG")

    listed = {
        project["title"]: project["source_count"] for project in writer.get("/projects").json()
    }
    opened = writer.get(f"/projects/{busy['id']}").json()
    renamed = writer.patch(f"/projects/{busy['id']}", json={"title": "Busier"}).json()

    assert listed == {"Busy": 3, "Empty": 0}
    assert (opened["source_count"], renamed["source_count"]) == (3, 3)
    assert writer.get(f"/projects/{empty['id']}").json()["source_count"] == 0


def _statements_to_get(writer: Browser, runtime: Runtime, path: str) -> int:
    statements: list[str] = []

    def record(*arguments: object) -> None:
        statements.append(str(arguments[2]))

    event.listen(runtime.engine, "before_cursor_execute", record)
    try:
        assert writer.get(path).status_code == 200
    finally:
        event.remove(runtime.engine, "before_cursor_execute", record)
    return len(statements)


def test_listing_projects_takes_as_many_queries_for_many_projects_as_for_one(
    writer: Browser, runtime: Runtime
) -> None:
    first = create_project(writer, title="Article 0")
    uploaded(writer, first["id"], "eval-run-notes.md", b"x")
    for_one = _statements_to_get(writer, runtime, "/projects")
    for number in range(1, 5):
        project = create_project(writer, title=f"Article {number}")
        uploaded(writer, project["id"], "eval-run-notes.md", b"x")

    assert _statements_to_get(writer, runtime, "/projects") == for_one


def test_listing_sources_takes_as_many_queries_for_many_articles_as_for_one(
    writer: Browser, runtime: Runtime
) -> None:
    first = Article(writer, runtime, two_claims())
    notes = first.add_source()
    listing = f"/projects/{first.project_id}/sources"
    for_one = _statements_to_get(writer, runtime, listing)

    assert first.attach(**passage(notes, 1)).status_code == 201
    for number in range(4):
        create_article(
            writer, first.project, document=_copying(notes["id"], title=f"Results {number}")
        )

    assert _statements_to_get(writer, runtime, listing) == for_one


# ---------------------------------------------------------------- whose they are


def test_a_source_is_found_only_in_its_own_project(writer: Browser) -> None:
    project = create_project(writer)
    other = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", b"x")
    base = f"/projects/{other['id']}/sources/{added['id']}"

    answers = [
        writer.get(base),
        writer.patch(base, json={"name": "Moved"}),
        writer.delete(base),
        writer.post(f"{base}/retry"),
        writer.get(f"{base}/revisions/1/segments"),
        writer.get(f"{base}/revisions/1/changes"),
        writer.get(f"{base}/revisions/1/text"),
        writer.get(f"{base}/revisions/1/original"),
        replace(writer, other["id"], added["id"], "x.md", b"x"),
    ]

    assert [(a.status_code, a.json()) for a in answers] == [
        (404, {"detail": "No such source."})
    ] * len(answers)
    assert [listed["id"] for listed in sources(writer, project["id"])] == [added["id"]]


def test_a_revision_that_does_not_exist_is_not_found(writer: Browser) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", b"x")
    base = f"/projects/{project['id']}/sources/{added['id']}/revisions"

    for route in ("segments", "changes", "text", "original"):
        response = writer.get(f"{base}/2/{route}")
        assert (response.status_code, response.json()) == (404, {"detail": "No such revision."})
    assert writer.get(f"{base}/0/segments").status_code == 422
    assert writer.get(f"{base}/99999999999999999999/segments").status_code == 422


def test_a_project_that_is_not_the_callers_has_no_sources_to_show(
    admin: Browser, writer: Browser, new_browser: Callable[..., Browser]
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", b"x")
    intruder = new_browser()
    enrol(admin, intruder, login="writer2", display_name="Writer Two", password=WRITER_TWO_PASSWORD)

    answers = [
        intruder.get(f"/projects/{project['id']}/sources"),
        intruder.get(f"/projects/{project['id']}/sources/{added['id']}"),
        upload(intruder, project["id"], "x.md", b"x"),
        intruder.get(f"/projects/{project['id']}/sources/search?q=x"),
    ]

    assert [(a.status_code, a.json()) for a in answers] == [
        (404, {"detail": "No such project."})
    ] * len(answers)
    assert len(sources(writer, project["id"])) == 1


def test_source_routes_need_a_session(browser: Browser, writer: Browser) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", b"x")
    base = f"/projects/{project['id']}/sources"

    assert browser.get(base).status_code == 401
    assert upload(browser, project["id"], "x.md", b"x").status_code == 401
    assert browser.get(f"{base}/{added['id']}/revisions/1/original").status_code == 401
    assert len(sources(writer, project["id"])) == 1
