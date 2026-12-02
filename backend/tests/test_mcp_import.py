"""Importing a pack of sources: preview what would happen, commit what was previewed."""

from __future__ import annotations

import hashlib
from typing import Any

import pytest
from sqlalchemy import func, select

from account_helpers import Browser, SteppedClock
from claim_helpers import CLAIM, NOTES, Article, passage, two_claims
from groundscribe.app.runtime import Runtime
from groundscribe.claims.enums import CheckOutcome
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.importing.limits import MAX_LIVE_PREVIEWS, PREVIEW_LIFETIME
from groundscribe.importing.models import StagedImport
from groundscribe.importing.schemas import NOTICE
from groundscribe.sources.errors import SourceLimitReached
from groundscribe.sources.models import Source
from mcp_helpers import ACCEPT, Agent
from source_helpers import read_sources

RESULTS = "suite,passed,failed\nretrieval-v2,6,4\n"
CONTRACT = "# Contract\n\nThe API returns a refusal as a sentence.\n"

GONE = "That preview has expired or does not exist. Call preview_source_import again."


def _project(agent: Agent, title: str = "Article") -> str:
    return str(agent.call("create_project", title=title).data["id"])


def _preview(agent: Agent, project_id: str, *items: dict[str, Any]) -> dict[str, Any]:
    previewed = agent.call("preview_source_import", project_id=project_id, sources=list(items))
    assert not previewed.is_error, previewed.text
    return previewed.data


def _commit(agent: Agent, import_id: str) -> dict[str, Any]:
    committed = agent.call("commit_source_import", import_id=import_id)
    assert not committed.is_error, committed.text
    return committed.data


def _import(agent: Agent, project_id: str, *items: dict[str, Any]) -> dict[str, Any]:
    return _commit(agent, _preview(agent, project_id, *items)["import_id"])


def _actions(preview: dict[str, Any]) -> list[str]:
    return [item["action"] for item in preview["items"]]


def _results(committed: dict[str, Any]) -> list[str]:
    return [item["result"] for item in committed["items"]]


def _held(agent: Agent, project_id: str) -> list[dict[str, Any]]:
    sources: list[dict[str, Any]] = agent.call("list_sources", project_id=project_id).data[
        "sources"
    ]
    return sources


# ---------------------------------------------------------------- the preview


def test_a_preview_says_what_each_of_three_items_would_do_and_adds_nothing(
    agent: Agent, writer: Browser
) -> None:
    project = _project(agent)
    items = [
        {"title": "Eval notes", "content": NOTES, "origin": "docs/eval/notes.md"},
        {"title": "Results", "content": RESULTS, "file_name": "results.csv"},
        {"title": "Contract", "content": CONTRACT, "origin": "docs/contract.md"},
    ]

    preview = _preview(agent, project, *items)

    assert _actions(preview) == ["add", "add", "add"]
    assert preview["counts"] == {"add": 3, "update": 0, "unchanged": 0, "rejected": 0}
    assert preview["project"] == {"id": project, "title": "Article"}
    assert preview["notice"] == NOTICE
    assert "sent to the writer's own model connection only when they draft" in preview["notice"]
    assert _held(agent, project) == []
    assert writer.get(f"/projects/{project}/sources").json() == []


def test_the_server_computes_the_hash_and_the_format_and_the_size_itself(agent: Agent) -> None:
    project = _project(agent)
    text = "Précis: 6 of 10 tests passed.\n"

    (item,) = _preview(agent, project, {"title": "Notes", "content": text})["items"]

    assert item["content_hash"] == hashlib.sha256(text.encode()).hexdigest()
    assert item["size_bytes"] == len(text.encode())
    assert (item["index"], item["title"], item["format"]) == (0, "Notes", "markdown")
    assert (item["reason"], item["source_id"]) == (None, None)


def test_a_preview_expires_in_an_hour(agent: Agent, clock: SteppedClock) -> None:
    project = _project(agent)

    preview = _preview(agent, project, {"title": "Notes", "content": NOTES})

    assert preview["expires_at"] == (clock() + PREVIEW_LIFETIME).isoformat().replace("+00:00", "Z")


def test_a_rejected_item_does_not_fail_the_others_and_says_what_to_change(
    agent: Agent,
) -> None:
    project = _project(agent)

    preview = _preview(
        agent,
        project,
        {"title": "Fine", "content": NOTES},
        {"title": "", "content": NOTES},
        {"title": "Nothing given"},
        {"title": "Both", "content": NOTES, "upload_id": "x"},
        {"title": "Blank", "content": "  \n\n "},
        {"title": "A scan", "content": NOTES, "file_name": "scan.pdf"},
        {"title": "Unknown upload", "upload_id": "no-such-upload"},
        {"title": "Dated wrongly", "content": NOTES, "origin_recorded_at": "last Tuesday"},
        {"title": "Far away", "content": NOTES, "origin": "x" * 1001},
        {"title": "Long text", "content": "w" * 2_000_001},
    )

    assert _actions(preview) == ["add"] + ["rejected"] * 9
    assert preview["counts"] == {"add": 1, "update": 0, "unchanged": 0, "rejected": 9}
    reasons = [item["reason"] for item in preview["items"][1:]]
    assert reasons == [
        "The title must be 1 to 200 characters long.",
        "Give the text as content, or a file as upload_id.",
        "Give either content or upload_id, not both.",
        "The content is empty.",
        "The file_name scan.pdf does not end in a text format that can be given as content "
        "(.csv, .js, .json, .log, .markdown, .md, .py, .rst, .sh, .sql, .text, .toml, .ts, .tsv, "
        ".txt, .yaml, .yml). Send a PDF or a Word file as an upload.",
        "No upload with that upload_id exists. Uploads are kept for 24 hours; "
        "upload the file again.",
        "The origin_recorded_at is not an ISO 8601 date or time, such as 2026-03-04T12:00:00Z.",
        "The origin can be up to 1,000 characters long.",
        "The content is 2,000,001 characters and the limit is 2,000,000. "
        "Send it as an upload instead.",
    ]
    assert all(item["content_hash"] is None for item in preview["items"][1:])


def test_two_items_with_the_same_origin_or_the_same_title_are_not_both_imported(
    agent: Agent,
) -> None:
    project = _project(agent)

    preview = _preview(
        agent,
        project,
        {"title": "One", "content": NOTES, "origin": "docs/notes.md"},
        {"title": "Two", "content": CONTRACT, "origin": "docs/notes.md"},
        {"title": "Same", "content": NOTES},
        {"title": "Same", "content": CONTRACT},
        {"title": "Same", "content": CONTRACT, "origin": "docs/other.md"},
    )

    assert _actions(preview) == ["add", "rejected", "add", "rejected", "add"]
    assert (
        preview["items"][1]["reason"]
        == "Item 0 in this call has the same origin. Send each source once."
    )
    assert (
        preview["items"][3]["reason"]
        == "Item 2 in this call has the same title. Send each source once."
    )


def test_a_project_holds_two_hundred_sources_and_the_preview_says_which_item_does_not_fit(
    agent: Agent, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("groundscribe.importing.previews.MAX_SOURCES_PER_PROJECT", 2)
    project = _project(agent)
    _import(agent, project, {"title": "First", "content": NOTES, "origin": "a.md"})

    preview = _preview(
        agent,
        project,
        {"title": "Second", "content": NOTES, "origin": "b.md"},
        {"title": "Third", "content": NOTES, "origin": "c.md"},
        {"title": "First, changed", "content": CONTRACT, "origin": "a.md"},
    )

    assert _actions(preview) == ["add", "rejected", "update"]
    assert preview["items"][1]["reason"] == (
        "The project already holds 2 sources, so this one cannot be added. "
        "Remove a source in the web app first."
    )


# ---------------------------------------------------------------- the commit


def test_a_commit_adds_exactly_what_was_previewed_and_queues_the_reading(
    agent: Agent, writer: Browser, runtime: Runtime
) -> None:
    project = _project(agent)
    preview = _preview(
        agent,
        project,
        {
            "title": "Eval notes",
            "content": NOTES,
            "origin": "docs/eval/notes.md",
            "origin_revision": "a1b2c3d",
            "origin_author": "The evaluation team",
            "origin_recorded_at": "2026-03-04T12:00:00Z",
        },
        {"title": "Results", "content": RESULTS, "file_name": "results.csv"},
        {"title": "Skipped", "content": ""},
    )

    committed = _commit(agent, preview["import_id"])

    assert _results(committed) == ["added", "added", "skipped"]
    assert committed["counts"] == {
        "added": 2,
        "updated": 0,
        "unchanged": 0,
        "skipped": 1,
        "failed": 0,
    }
    assert committed["project"] == {"id": project, "title": "Article"}
    assert committed["url_path"] == f"/projects/{project}/sources"
    assert committed["notice"] == (
        "Reading the text of 2 sources has been queued. "
        "Call list_sources to see when their status is ready."
    )
    assert [(i["index"], i["title"], i["revision"]) for i in committed["items"]] == [
        (0, "Eval notes", 1),
        (1, "Results", 1),
        (2, "Skipped", None),
    ]
    assert committed["items"][2]["reason"] == "The content is empty."
    listed = writer.get(f"/projects/{project}/sources").json()
    assert {s["id"] for s in listed} == {i["source_id"] for i in committed["items"][:2]}
    assert {s["revision"]["status"] for s in listed} == {"processing"}
    read_sources(runtime)
    assert {s["revision"]["status"] for s in writer.get(f"/projects/{project}/sources").json()} == {
        "ready"
    }


def test_imported_sources_are_evidence_and_keep_where_they_came_from(
    agent: Agent, writer: Browser
) -> None:
    project = _project(agent)
    committed = _import(
        agent,
        project,
        {
            "title": "Eval notes",
            "content": NOTES,
            "origin": "docs/eval/notes.md",
            "origin_revision": "a1b2c3d",
            "origin_author": "The evaluation team",
            "origin_recorded_at": "2026-03-04T12:00:00+02:00",
        },
    )

    found = writer.get(f"/projects/{project}/sources/{committed['items'][0]['source_id']}").json()

    assert (found["name"], found["role"], found["origin"]) == (
        "Eval notes",
        "source",
        "docs/eval/notes.md",
    )
    assert found["media_type"] == "text/markdown"
    revision = found["revision"]
    assert revision["content_hash"] == hashlib.sha256(NOTES.encode()).hexdigest()
    assert revision["origin_revision"] == "a1b2c3d"
    assert revision["origin_author"] == "The evaluation team"
    assert revision["origin_recorded_at"] == "2026-03-04T10:00:00Z"
    assert found["revisions"] == [revision]


def test_the_original_is_kept_byte_for_byte(agent: Agent, writer: Browser) -> None:
    project = _project(agent)
    text = "# Précis\r\n\r\nLine endings and accents are kept: café, 6 of 10.\r\n"
    source_id = _import(agent, project, {"title": "Précis", "content": text})["items"][0][
        "source_id"
    ]

    original = writer.get(f"/projects/{project}/sources/{source_id}/revisions/1/original")

    assert original.content == text.encode()


def test_committing_the_same_import_twice_returns_the_same_result_and_adds_nothing(
    agent: Agent, runtime: Runtime
) -> None:
    project = _project(agent)
    preview = _preview(agent, project, {"title": "Notes", "content": NOTES, "origin": "n.md"})

    first = _commit(agent, preview["import_id"])
    second = _commit(agent, preview["import_id"])

    assert second == first
    assert len(_held(agent, project)) == 1
    with runtime.read_transaction() as session:
        assert session.scalar(select(func.count()).select_from(Source)) == 1


def test_importing_the_same_thing_again_adds_nothing_and_a_changed_file_adds_a_revision(
    agent: Agent, runtime: Runtime
) -> None:
    project = _project(agent)
    _import(
        agent,
        project,
        {"title": "Notes", "content": NOTES, "origin": "docs/notes.md"},
        {"title": "Results", "content": RESULTS, "origin": "results.csv", "file_name": "r.csv"},
        {"title": "Contract", "content": CONTRACT, "origin": "docs/contract.md"},
    )
    read_sources(runtime)
    before = {s["origin"]: s for s in _held(agent, project)}

    again = _preview(
        agent,
        project,
        {"title": "Notes", "content": NOTES, "origin": "docs/notes.md"},
        {
            "title": "Results",
            "content": RESULTS.replace("6,4", "7,3"),
            "origin": "results.csv",
            "file_name": "r.csv",
        },
        {"title": "A new one", "content": CONTRACT, "origin": "docs/new.md"},
    )

    assert _actions(again) == ["unchanged", "update", "add"]
    assert again["items"][0]["source_id"] == before["docs/notes.md"]["id"]
    assert again["items"][1]["source_id"] == before["results.csv"]["id"]
    assert again["items"][2]["source_id"] is None
    assert again["counts"] == {"add": 1, "update": 1, "unchanged": 1, "rejected": 0}

    committed = _commit(agent, again["import_id"])

    assert _results(committed) == ["unchanged", "updated", "added"]
    assert [item["revision"] for item in committed["items"]] == [1, 2, 1]
    read_sources(runtime)
    after = {s["origin"]: s for s in _held(agent, project)}
    assert len(after) == 4
    assert after["docs/notes.md"]["revision"] == 1
    assert after["results.csv"]["revision"] == 2
    assert after["results.csv"]["content_hash"] != before["results.csv"]["content_hash"]
    assert after["results.csv"]["id"] == before["results.csv"]["id"]


def test_an_update_keeps_the_earlier_revision_and_its_name(
    agent: Agent, writer: Browser, runtime: Runtime
) -> None:
    project = _project(agent)
    source_id = _import(agent, project, {"title": "Notes", "content": NOTES, "origin": "n.md"})[
        "items"
    ][0]["source_id"]
    writer.patch(f"/projects/{project}/sources/{source_id}", json={"name": "Renamed by the writer"})

    _import(
        agent,
        project,
        {
            "title": "Notes",
            "content": CONTRACT,
            "origin": "n.md",
            "origin_revision": "second",
        },
    )

    found = writer.get(f"/projects/{project}/sources/{source_id}").json()
    assert found["name"] == "Renamed by the writer"
    assert [r["ordinal"] for r in found["revisions"]] == [2, 1]
    assert [r["origin_revision"] for r in found["revisions"]] == ["second", None]
    original = writer.get(f"/projects/{project}/sources/{source_id}/revisions/1/original")
    assert original.content == NOTES.encode()


def test_a_changed_source_makes_the_claims_that_rest_on_it_out_of_date(
    agent: Agent, writer: Browser, runtime: Runtime
) -> None:
    article = Article(writer, runtime, two_claims())
    imported = _import(
        agent, article.project_id, {"title": "Eval notes", "content": NOTES, "origin": "n.md"}
    )
    read_sources(runtime)
    source = writer.get(
        f"/projects/{article.project_id}/sources/{imported['items'][0]['source_id']}"
    ).json()
    assert article.attach(**passage(source, 1)).status_code == 201
    article.check(CheckOutcome.EVIDENCE_LINKED)

    _import(
        agent,
        article.project_id,
        {"title": "Eval notes", "content": NOTES.replace("6 of 10", "9 of 10"), "origin": "n.md"},
    )
    read_sources(runtime)

    assert (article.claim()["state"], article.claim()["reason"]) == (
        "needs_rechecking",
        "The source passage changed after this was last checked.",
    )
    assert article.claim(CLAIM)["evidence"][0]["stale"] is True


def test_without_an_origin_the_title_is_what_recognises_a_source_that_has_none(
    agent: Agent, writer: Browser
) -> None:
    project = _project(agent)
    writer.post(f"/projects/{project}/sources/text", json={"name": "Eval notes", "text": NOTES})
    _import(agent, project, {"title": "Dataset", "content": RESULTS, "origin": "Eval notes"})

    preview = _preview(
        agent,
        project,
        {"title": "Eval notes", "content": NOTES},
        {"title": "Eval notes", "content": CONTRACT, "origin": "other/eval-notes.md"},
    )

    # The first is the writer's own source, by title; the second names an origin no source has.
    assert _actions(preview) == ["unchanged", "add"]
    other = _preview(agent, project, {"title": "Dataset", "content": RESULTS})
    # A title is never a reason to overwrite a source that is known by where it came from.
    assert _actions(other) == ["add"]


def test_a_batch_can_be_committed_after_the_project_changed_and_is_judged_again(
    agent: Agent, writer: Browser, runtime: Runtime
) -> None:
    project = _project(agent)
    item = {"title": "Notes", "content": NOTES, "origin": "n.md"}
    stale = _preview(agent, project, item)
    assert _actions(stale) == ["add"]
    _import(agent, project, item)

    committed = _commit(agent, stale["import_id"])

    assert _results(committed) == ["unchanged"]
    assert len(_held(agent, project)) == 1


def test_a_source_deleted_after_the_preview_is_added_again_by_the_commit(
    agent: Agent, writer: Browser
) -> None:
    project = _project(agent)
    item = {"title": "Notes", "content": NOTES, "origin": "n.md"}
    source_id = _import(agent, project, item)["items"][0]["source_id"]
    unchanged = _preview(agent, project, item)
    assert _actions(unchanged) == ["unchanged"]
    writer.delete(f"/projects/{project}/sources/{source_id}")

    committed = _commit(agent, unchanged["import_id"])

    assert _results(committed) == ["added"]
    assert committed["items"][0]["source_id"] != source_id


def test_a_source_changed_after_the_preview_is_updated_by_the_commit(agent: Agent) -> None:
    project = _project(agent)
    item = {"title": "Notes", "content": NOTES, "origin": "n.md"}
    _import(agent, project, item)
    unchanged = _preview(agent, project, item)
    _import(agent, project, {**item, "content": CONTRACT})

    committed = _commit(agent, unchanged["import_id"])

    assert _results(committed) == ["updated"]
    assert committed["items"][0]["revision"] == 3


def test_a_commit_that_finds_the_project_full_fails_the_item_with_the_reason(
    agent: Agent, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("groundscribe.sources.library.MAX_SOURCES_PER_PROJECT", 1)
    project = _project(agent)
    previewed = _preview(
        agent,
        project,
        {"title": "First", "content": NOTES, "origin": "a.md"},
        {"title": "Second", "content": CONTRACT, "origin": "b.md"},
    )

    committed = _commit(agent, previewed["import_id"])

    assert _results(committed) == ["added", "failed"]
    assert committed["items"][1]["reason"] == str(SourceLimitReached())
    assert committed["counts"]["failed"] == 1
    assert [s["title"] for s in _held(agent, project)] == ["First"]


def test_a_commit_with_nothing_to_import_says_so(agent: Agent) -> None:
    project = _project(agent)
    item = {"title": "Notes", "content": NOTES, "origin": "n.md"}
    _import(agent, project, item)

    committed = _import(agent, project, item, {"title": "", "content": "x"})

    assert committed["notice"] == "Nothing was added or changed, so nothing is being read."
    assert _results(committed) == ["unchanged", "skipped"]


# ---------------------------------------------------------------- how long and whose


def test_a_preview_cannot_be_committed_after_an_hour_and_the_sentence_says_what_to_do(
    agent: Agent, clock: SteppedClock
) -> None:
    project = _project(agent)
    preview = _preview(agent, project, {"title": "Notes", "content": NOTES})

    clock.advance(hours=1, seconds=1)
    committed = agent.call("commit_source_import", import_id=preview["import_id"])

    assert committed.is_error is True
    assert committed.text == f"Error executing tool commit_source_import: {GONE}"
    assert _held(agent, project) == []


def test_a_preview_can_still_be_committed_just_before_it_expires(
    agent: Agent, clock: SteppedClock
) -> None:
    project = _project(agent)
    preview = _preview(agent, project, {"title": "Notes", "content": NOTES})

    clock.advance(minutes=59, seconds=59)

    assert _results(_commit(agent, preview["import_id"])) == ["added"]


def test_an_unknown_import_id_is_told_the_same_as_an_expired_one(agent: Agent) -> None:
    unknown = agent.call("commit_source_import", import_id="no-such-import")

    assert unknown.is_error is True
    assert unknown.text == f"Error executing tool commit_source_import: {GONE}"


def test_another_users_preview_cannot_be_committed_or_previewed_into(
    agent: Agent, agent2: Agent
) -> None:
    project = _project(agent)
    preview = _preview(agent, project, {"title": "Notes", "content": NOTES})

    stolen = agent2.call("commit_source_import", import_id=preview["import_id"])
    intruding = agent2.call(
        "preview_source_import",
        project_id=project,
        sources=[{"title": "Planted", "content": CONTRACT}],
    )

    assert stolen.is_error and stolen.text.endswith(GONE)
    assert intruding.is_error
    assert intruding.text.endswith("No project with that id. Call list_projects.")
    assert _held(agent, project) == []
    assert _results(_commit(agent, preview["import_id"])) == ["added"]


def test_a_commit_made_after_the_project_was_deleted_is_gone(agent: Agent, writer: Browser) -> None:
    project = _project(agent)
    preview = _preview(agent, project, {"title": "Notes", "content": NOTES})
    writer.delete(f"/projects/{project}")

    committed = agent.call("commit_source_import", import_id=preview["import_id"])

    assert committed.is_error and committed.text.endswith(GONE)


def test_two_users_can_import_the_same_origin_into_their_own_projects(
    agent: Agent, agent2: Agent
) -> None:
    item = {"title": "Notes", "content": NOTES, "origin": "docs/notes.md"}

    mine = _import(agent, _project(agent), item)
    theirs = _import(agent2, _project(agent2), item)

    assert mine["items"][0]["source_id"] != theirs["items"][0]["source_id"]
    assert _results(mine) == _results(theirs) == ["added"]


# ---------------------------------------------------------------- what is kept in between


def _staged(runtime: Runtime) -> tuple[int, int]:
    """How many staged batches and staged snapshots the database holds."""
    with runtime.read_transaction() as session:
        return (
            session.scalar(select(func.count()).select_from(StagedImport)) or 0,
            session.scalar(
                select(func.count())
                .select_from(ArtifactSnapshot)
                .where(ArtifactSnapshot.artifact_type == "staged_import")
            )
            or 0,
        )


def test_a_batch_is_staged_with_its_bytes_until_it_is_committed_and_then_only_its_result(
    agent: Agent, runtime: Runtime
) -> None:
    project = _project(agent)
    preview = _preview(
        agent,
        project,
        {"title": "Notes", "content": NOTES},
        {"title": "Contract", "content": CONTRACT},
        {"title": "Nothing", "content": ""},
    )
    assert _staged(runtime) == (1, 2)

    _commit(agent, preview["import_id"])

    assert _staged(runtime) == (1, 0)
    with runtime.read_transaction() as session:
        row = session.scalars(select(StagedImport)).one()
        assert row.staged_bytes == 0 and row.result is not None


def test_what_is_committed_is_what_was_previewed_whatever_is_sent_afterwards(
    agent: Agent, writer: Browser
) -> None:
    project = _project(agent)
    preview = _preview(agent, project, {"title": "Notes", "content": NOTES, "origin": "n.md"})

    # Nothing sent to the commit but the id can change what it imports.
    committed = _commit(agent, preview["import_id"])

    source_id = committed["items"][0]["source_id"]
    original = writer.get(f"/projects/{project}/sources/{source_id}/revisions/1/original")
    assert original.content == NOTES.encode()


def test_expired_batches_are_removed_when_anybody_previews_again(
    agent: Agent, agent2: Agent, writer2: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    project = _project(agent)
    _preview(agent, project, {"title": "Notes", "content": NOTES})
    assert _staged(runtime) == (1, 1)

    clock.advance(hours=2)
    _preview(agent2, _project(agent2), {"title": "Other", "content": CONTRACT})

    assert _staged(runtime) == (1, 1)
    with runtime.read_transaction() as session:
        (row,) = session.scalars(select(StagedImport))
    # The one that is left is the second user's, whose preview it was that did the removing.
    second = writer2.user()
    assert second is not None
    assert row.user_id == second["id"]


def test_deleting_a_project_removes_the_batches_staged_for_it(
    agent: Agent, writer: Browser, runtime: Runtime
) -> None:
    project = _project(agent)
    _preview(agent, project, {"title": "Notes", "content": NOTES})
    assert _staged(runtime) == (1, 1)

    writer.delete(f"/projects/{project}")

    assert _staged(runtime) == (0, 0)


# ---------------------------------------------------------------- what an import leaves alone


def _web_source(writer: Browser, project: str, name: str, text: str, **body: Any) -> dict[str, Any]:
    made = writer.post(
        f"/projects/{project}/sources/text", json={"name": name, "text": text, **body}
    )
    assert made.status_code == 201, made.text
    return dict(made.json())


def test_an_existing_draft_is_never_matched_by_title_or_overwritten(
    agent: Agent, writer: Browser, runtime: Runtime
) -> None:
    project = _project(agent)
    draft = _web_source(writer, project, "Notes", "My own words.", role="draft")

    preview = _preview(agent, project, {"title": "Notes", "content": NOTES})
    committed = _commit(agent, preview["import_id"])

    assert _actions(preview) == ["add"]
    assert _results(committed) == ["added"]
    found = writer.get(f"/projects/{project}/sources/{draft['id']}").json()
    assert (found["role"], len(found["revisions"])) == ("draft", 1)
    original = writer.get(f"/projects/{project}/sources/{draft['id']}/revisions/1/original")
    assert original.content == b"My own words."


def test_a_draft_does_not_adopt_an_origin_though_it_holds_the_same_bytes(
    agent: Agent, writer: Browser
) -> None:
    project = _project(agent)
    _web_source(writer, project, "Notes", NOTES, role="draft")

    preview = _preview(agent, project, {"title": "Notes", "content": NOTES, "origin": "n.md"})

    assert _actions(preview) == ["add"]


def test_a_draft_still_counts_towards_the_limit_of_sources(
    agent: Agent, writer: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("groundscribe.importing.previews.MAX_SOURCES_PER_PROJECT", 1)
    project = _project(agent)
    _web_source(writer, project, "My earlier draft", "Words.", role="draft")

    preview = _preview(agent, project, {"title": "Notes", "content": NOTES, "origin": "n.md"})

    assert _actions(preview) == ["rejected"]
    assert "already holds 1 sources" in preview["items"][0]["reason"]


def test_a_source_without_an_origin_that_holds_the_same_bytes_is_the_source_and_gets_the_origin(
    agent: Agent, writer: Browser, runtime: Runtime
) -> None:
    project = _project(agent)
    pasted = _web_source(writer, project, "Eval notes", NOTES)
    read_sources(runtime)
    item = {"title": "docs/eval/notes.md", "content": NOTES, "origin": "docs/eval/notes.md"}

    preview = _preview(agent, project, item)
    committed = _commit(agent, preview["import_id"])

    assert _actions(preview) == ["unchanged"]
    assert preview["items"][0]["source_id"] == pasted["id"]
    assert _results(committed) == ["unchanged"]
    assert committed["items"][0]["source_id"] == pasted["id"]
    found = writer.get(f"/projects/{project}/sources/{pasted['id']}").json()
    assert (found["name"], found["origin"], len(found["revisions"])) == (
        "Eval notes",
        "docs/eval/notes.md",
        1,
    )
    assert _actions(_preview(agent, project, item)) == ["unchanged"]
    assert len(_held(agent, project)) == 1


def test_bytes_that_differ_or_belong_to_another_item_do_not_adopt_a_source(
    agent: Agent, writer: Browser
) -> None:
    project = _project(agent)
    _web_source(writer, project, "Eval notes", NOTES)

    preview = _preview(
        agent,
        project,
        {"title": "Changed", "content": CONTRACT, "origin": "a.md"},
        {"title": "First", "content": NOTES, "origin": "b.md"},
        {"title": "Second", "content": NOTES, "origin": "c.md"},
    )

    assert _actions(preview) == ["add", "unchanged", "add"]


def test_a_source_that_has_this_origin_is_matched_by_it_and_not_by_its_bytes(
    agent: Agent, writer: Browser
) -> None:
    project = _project(agent)
    _web_source(writer, project, "Same bytes", NOTES)
    held = _import(agent, project, {"title": "Held", "content": CONTRACT, "origin": "n.md"})

    preview = _preview(agent, project, {"title": "Held", "content": NOTES, "origin": "n.md"})

    assert _actions(preview) == ["update"]
    assert preview["items"][0]["source_id"] == held["items"][0]["source_id"]


def test_an_unchanged_item_records_a_newer_revision_author_and_time_without_a_new_revision(
    agent: Agent, writer: Browser, runtime: Runtime
) -> None:
    project = _project(agent)
    item = {"title": "Notes", "content": NOTES, "origin": "n.md", "origin_revision": "a1b2c3d"}
    source_id = _import(agent, project, item)["items"][0]["source_id"]
    read_sources(runtime)

    newer = {
        **item,
        "origin_revision": "e4f5a6b",
        "origin_author": "The evaluation team",
        "origin_recorded_at": "2026-04-01T09:00:00Z",
    }
    committed = _import(agent, project, newer)
    found = writer.get(f"/projects/{project}/sources/{source_id}").json()

    assert _results(committed) == ["unchanged"]
    assert [r["ordinal"] for r in found["revisions"]] == [1]
    revision = found["revision"]
    assert revision["origin_revision"] == "e4f5a6b"
    assert revision["origin_author"] == "The evaluation team"
    assert revision["origin_recorded_at"] == "2026-04-01T09:00:00Z"
    assert revision["status"] == "ready"


def test_an_unchanged_item_that_says_less_does_not_discard_what_is_known(
    agent: Agent, writer: Browser
) -> None:
    project = _project(agent)
    full = {
        "title": "Notes",
        "content": NOTES,
        "origin": "n.md",
        "origin_revision": "a1b2c3d",
        "origin_author": "The evaluation team",
    }
    source_id = _import(agent, project, full)["items"][0]["source_id"]

    _import(agent, project, {"title": "Notes", "content": NOTES, "origin": "n.md"})

    revision = writer.get(f"/projects/{project}/sources/{source_id}").json()["revision"]
    assert (revision["origin_revision"], revision["origin_author"]) == (
        "a1b2c3d",
        "The evaluation team",
    )


def test_recording_a_newer_origin_leaves_the_claims_that_rest_on_the_source_alone(
    agent: Agent, writer: Browser, runtime: Runtime
) -> None:
    article = Article(writer, runtime, two_claims())
    item = {"title": "Eval notes", "content": NOTES, "origin": "n.md", "origin_revision": "one"}
    imported = _import(agent, article.project_id, item)
    read_sources(runtime)
    source = writer.get(
        f"/projects/{article.project_id}/sources/{imported['items'][0]['source_id']}"
    ).json()
    assert article.attach(**passage(source, 1)).status_code == 201
    article.check(CheckOutcome.EVIDENCE_LINKED)

    _import(agent, article.project_id, {**item, "origin_revision": "two"})
    read_sources(runtime)

    assert article.state() == "evidence_linked"


# ---------------------------------------------------------------- how many previews wait


def test_twenty_previews_wait_and_a_new_one_removes_the_oldest_with_its_bytes(
    agent: Agent, runtime: Runtime, clock: SteppedClock
) -> None:
    project = _project(agent)
    ids = []
    for number in range(MAX_LIVE_PREVIEWS + 1):
        clock.advance(seconds=1)
        previewed = _preview(agent, project, {"title": f"Notes {number}", "content": NOTES})
        ids.append(previewed["import_id"])

    assert _staged(runtime) == (MAX_LIVE_PREVIEWS, MAX_LIVE_PREVIEWS)
    gone = agent.call("commit_source_import", import_id=ids[0])
    assert gone.is_error is True and gone.text.endswith(GONE)
    assert _results(_commit(agent, ids[1])) == ["added"]
    assert _results(_commit(agent, ids[-1])) == ["added"]


def test_one_users_previews_do_not_remove_anothers(
    agent: Agent, agent2: Agent, runtime: Runtime, clock: SteppedClock
) -> None:
    mine = _project(agent)
    first = _preview(agent, mine, {"title": "Notes", "content": NOTES})
    theirs = _project(agent2)
    for number in range(MAX_LIVE_PREVIEWS + 2):
        clock.advance(seconds=1)
        _preview(agent2, theirs, {"title": f"Notes {number}", "content": CONTRACT})

    assert _results(_commit(agent, first["import_id"])) == ["added"]


# ---------------------------------------------------------------- what the protocol layer refuses


def test_a_lone_surrogate_in_a_call_is_refused_before_a_tool_sees_it(agent: Agent) -> None:
    body = (
        '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"preview_source_import",'
        '"arguments":{"project_id":"p","sources":[{"title":"T","content":"a\\ud800b"}]}}}'
    )

    refused = agent.post(
        "/mcp", content=body, headers={"Content-Type": "application/json", "Accept": ACCEPT}
    )

    assert refused.status_code == 400
