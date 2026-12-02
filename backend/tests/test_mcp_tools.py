"""The tools a program is offered, and the ones that list and read."""

from __future__ import annotations

import json
import re
from typing import Any

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from account_helpers import Browser
from groundscribe import __version__
from groundscribe.accounts.errors import InvalidInput
from groundscribe.app.runtime import Runtime
from groundscribe.db import BUSY_DETAIL
from groundscribe.mcp_server.access import run
from groundscribe.mcp_server.descriptions import INSTRUCTIONS
from groundscribe.mcp_server.tools import MAX_TEXT_LIMIT
from groundscribe.projects.models import Article
from mcp_helpers import Agent
from source_helpers import read_sources

TOOLS = [
    "list_projects",
    "create_project",
    "list_sources",
    "get_source",
    "preview_source_import",
    "commit_source_import",
]

#: What a source's text reads like once it is imported.
NOTES = "# Run\n\nSuite: retrieval-v2. 6 of 10 tests passed.\n\nThe reranker was off.\n"


def _project(agent: Agent, title: str = "Article") -> str:
    return str(agent.call("create_project", title=title).data["id"])


def _import(agent: Agent, project_id: str, *items: dict[str, Any]) -> dict[str, Any]:
    previewed = agent.call("preview_source_import", project_id=project_id, sources=list(items))
    assert not previewed.is_error, previewed.text
    committed = agent.call("commit_source_import", import_id=previewed.data["import_id"])
    assert not committed.is_error, committed.text
    return committed.data


# ---------------------------------------------------------------- what is offered


def test_the_server_offers_these_six_tools_and_no_others(agent: Agent) -> None:
    assert [tool["name"] for tool in agent.tools()] == TOOLS


def test_the_tools_that_only_read_say_so_and_the_commit_says_it_is_safe_to_repeat(
    agent: Agent,
) -> None:
    hints = {tool["name"]: tool["annotations"] for tool in agent.tools()}

    for name in ("list_projects", "list_sources", "get_source", "preview_source_import"):
        assert hints[name]["readOnlyHint"] is True
    # Each preview stages a batch and answers a new id, so repeating it is not doing it once.
    assert hints["preview_source_import"]["idempotentHint"] is False
    for name in ("list_projects", "list_sources", "get_source"):
        assert hints[name]["idempotentHint"] is True
    assert hints["commit_source_import"]["readOnlyHint"] is False
    assert hints["commit_source_import"]["destructiveHint"] is False
    assert hints["commit_source_import"]["idempotentHint"] is True
    assert hints["create_project"]["readOnlyHint"] is False
    assert hints["create_project"]["idempotentHint"] is False
    assert all(hint["openWorldHint"] is False for hint in hints.values())


def test_every_tool_has_a_title_a_person_could_read(agent: Agent) -> None:
    titles = {tool["name"]: tool["title"] for tool in agent.tools()}

    assert titles == {
        "list_projects": "List projects",
        "create_project": "Create a project",
        "list_sources": "List a project's sources",
        "get_source": "Read a source",
        "preview_source_import": "Preview a source import",
        "commit_source_import": "Commit a source import",
    }


def test_get_source_says_in_its_schema_how_much_text_it_gives(agent: Agent) -> None:
    (tool,) = [tool for tool in agent.tools() if tool["name"] == "get_source"]
    properties = tool["inputSchema"]["properties"]

    assert (properties["limit"]["minimum"], properties["limit"]["maximum"]) == (1, 50_000)
    assert properties["offset"]["minimum"] == 0


def test_every_tool_has_a_typed_input_and_a_typed_output_with_described_fields(
    agent: Agent,
) -> None:
    for tool in agent.tools():
        assert len(tool["description"]) > 60, tool["name"]
        assert tool["inputSchema"]["type"] == "object"
        assert tool["outputSchema"]["type"] == "object", tool["name"]
        for name, field in tool["inputSchema"]["properties"].items():
            assert field.get("description"), f"{tool['name']}.{name} has no description"


def test_the_preview_tells_a_program_how_to_upload_a_file_without_guessing(agent: Agent) -> None:
    (preview,) = [tool for tool in agent.tools() if tool["name"] == "preview_source_import"]
    description = preview["description"]

    for needed in (
        "POST",
        "/mcp/uploads",
        "multipart/form-data",
        '"file"',
        "Authorization: Bearer",
        "upload_id",
        "25 MB",
        "24 hours",
        "2,000,000",
    ):
        assert needed in description

    fields = preview["inputSchema"]["$defs"]["SourceInput"]["properties"]
    assert set(fields) == {
        "title",
        "content",
        "upload_id",
        "file_name",
        "origin",
        "origin_revision",
        "origin_author",
        "origin_recorded_at",
    }
    assert preview["inputSchema"]["properties"]["sources"]["maxItems"] == 50
    assert preview["inputSchema"]["properties"]["sources"]["minItems"] == 1


def test_no_name_of_an_assistant_or_a_model_is_in_what_the_server_says(agent: Agent) -> None:
    said = json.dumps(agent.tools()) + INSTRUCTIONS

    assert not re.search(r"claude|anthropic|openai|gpt|gemini|copilot|cursor", said, re.I)


def test_the_server_says_what_it_is_for_and_in_which_order_to_use_it(agent: Agent) -> None:
    response = agent.rpc(
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "test-client", "version": "1"},
        },
    )

    result = response.json()["result"]
    assert result["serverInfo"]["name"] == "groundscribe"
    assert result["serverInfo"]["version"] == __version__
    said = result["instructions"]
    assert said == INSTRUCTIONS
    assert said.index("list_projects") < said.index("preview_source_import")
    assert said.index("preview_source_import") < said.index("commit_source_import")
    assert "never writes, edits or publishes an article" in said
    assert "originals, not summaries" in said
    assert "sends nothing to a model" in said


# ---------------------------------------------------------------- projects


def test_create_project_makes_an_empty_project_the_writer_then_sees(
    agent: Agent, writer: Browser, runtime: Runtime
) -> None:
    made = agent.call("create_project", title="  Notes on a failed eval  ")

    assert made.is_error is False
    assert made.data["title"] == "Notes on a failed eval"
    (listed,) = writer.get("/projects").json()
    assert listed["id"] == made.data["id"]
    assert listed["title"] == "Notes on a failed eval"
    assert (listed["article_count"], listed["source_count"]) == (1, 0)
    with runtime.read_transaction() as session:
        (first,) = session.scalars(select(Article).where(Article.project_id == listed["id"]))
        document = writer.get(f"/projects/{listed['id']}/articles/{first.id}/document").json()
    assert document["article"]["revision_ordinal"] == 1
    assert document["article"]["word_count"] == 0


@pytest.mark.parametrize("title", ["", "   ", "x" * 201])
def test_create_project_refuses_a_title_it_cannot_use_with_a_sentence(
    agent: Agent, title: str
) -> None:
    made = agent.call("create_project", title=title)

    assert made.is_error is True
    assert (
        made.text
        == "Error executing tool create_project: The title must be 1 to 200 characters long."
    )


def test_list_projects_gives_the_callers_projects_newest_first_with_their_source_counts(
    agent: Agent, clock: Any
) -> None:
    first = _project(agent, "First")
    clock.advance(minutes=1)
    second = _project(agent, "Second")
    clock.advance(minutes=1)
    _import(agent, first, {"title": "Notes", "content": NOTES})

    listed = agent.call("list_projects").data["projects"]

    assert [(p["id"], p["title"], p["article_count"], p["source_count"]) for p in listed] == [
        (second, "Second", 1, 0),
        (first, "First", 1, 1),
    ]
    assert set(listed[0]) == {"id", "title", "updated_at", "article_count", "source_count"}


def test_list_projects_counts_the_articles_a_project_holds(agent: Agent, writer: Browser) -> None:
    alone = _project(agent, "Alone")
    shared = _project(agent, "Shared")
    for title in ("Second article", "Third article"):
        made = writer.post(f"/projects/{shared}/articles", json={"title": title})
        assert made.status_code == 201, made.text

    listed = {p["id"]: p["article_count"] for p in agent.call("list_projects").data["projects"]}

    assert listed == {alone: 1, shared: 3}


def test_list_projects_never_shows_another_users_project(agent: Agent, agent2: Agent) -> None:
    _project(agent, "Mine")

    assert agent2.call("list_projects").data == {"projects": []}


# ---------------------------------------------------------------- sources


def test_list_sources_shows_where_each_came_from_and_whether_it_has_been_read(
    agent: Agent, runtime: Runtime
) -> None:
    project = _project(agent)
    _import(
        agent,
        project,
        {
            "title": "Eval notes",
            "content": NOTES,
            "origin": "docs/eval/notes.md",
            "origin_revision": "a1b2c3d",
        },
        {"title": "Results", "content": "suite,passed\nretrieval-v2,6\n", "file_name": "r.csv"},
    )

    waiting = agent.call("list_sources", project_id=project).data["sources"]
    read_sources(runtime)
    ready = agent.call("list_sources", project_id=project).data["sources"]

    # The clock of a test stands still, so two sources made at once come in no set order.
    assert sorted((s["title"], s["status"], s["char_count"]) for s in waiting) == [
        ("Eval notes", "processing", 0),
        ("Results", "processing", 0),
    ]
    notes, results = sorted(ready, key=lambda source: source["title"])
    assert (notes["origin"], notes["format"], notes["status"]) == (
        "docs/eval/notes.md",
        "markdown",
        "ready",
    )
    assert (notes["revision"], notes["origin_revision"], notes["char_count"]) == (
        1,
        "a1b2c3d",
        len(NOTES),
    )
    assert re.fullmatch(r"[0-9a-f]{64}", notes["content_hash"])
    assert (results["origin"], results["format"], results["origin_revision"]) == (None, "csv", None)
    assert set(notes) == {
        "id",
        "title",
        "origin",
        "format",
        "status",
        "status_detail",
        "char_count",
        "content_hash",
        "revision",
        "origin_revision",
        "updated_at",
    }


def test_list_sources_includes_what_the_writer_added_but_not_an_existing_draft(
    agent: Agent, writer: Browser
) -> None:
    project = _project(agent)
    writer.post(
        f"/projects/{project}/sources/text", json={"name": "Pasted notes", "text": "Words."}
    )
    writer.post(
        f"/projects/{project}/sources/text",
        json={"name": "My earlier draft", "text": "Some words.", "role": "draft"},
    )

    listed = agent.call("list_sources", project_id=project).data["sources"]

    assert [(source["title"], source["origin"]) for source in listed] == [("Pasted notes", None)]
    assert "role" not in listed[0]


def test_get_source_answers_a_draft_as_it_answers_an_id_that_is_not_there(
    agent: Agent, writer: Browser
) -> None:
    project = _project(agent)
    draft = writer.post(
        f"/projects/{project}/sources/text",
        json={"name": "My earlier draft", "text": "Some words.", "role": "draft"},
    ).json()

    found = agent.call("get_source", project_id=project, source_id=draft["id"])
    absent = agent.call("get_source", project_id=project, source_id="no-such-source")

    assert found.is_error is True
    assert found.text == absent.text


def test_get_source_gives_the_text_in_pieces_and_says_whether_there_is_more(
    agent: Agent, runtime: Runtime
) -> None:
    project = _project(agent)
    imported = _import(
        agent,
        project,
        {
            "title": "Eval notes",
            "content": NOTES,
            "origin": "docs/eval/notes.md",
            "origin_author": "The evaluation team",
            "origin_recorded_at": "2026-03-04",
        },
    )
    source_id = imported["items"][0]["source_id"]
    read_sources(runtime)

    whole = agent.call("get_source", project_id=project, source_id=source_id).data
    first = agent.call("get_source", project_id=project, source_id=source_id, limit=10).data
    rest = agent.call("get_source", project_id=project, source_id=source_id, offset=10).data

    assert whole["text"] == NOTES
    assert (whole["total_chars"], whole["truncated"]) == (len(NOTES), False)
    assert (first["text"], first["truncated"]) == (NOTES[:10], True)
    assert first["text"] + rest["text"] == NOTES
    assert rest["truncated"] is False
    assert whole["origin_author"] == "The evaluation team"
    assert whole["origin_recorded_at"].startswith("2026-03-04T00:00:00")
    assert whole["status"] == "ready"


def test_get_source_gives_the_most_it_may_and_no_text_past_the_end(
    agent: Agent, runtime: Runtime
) -> None:
    project = _project(agent)
    text = "A sentence of the source. " * 3000
    source_id = _import(agent, project, {"title": "Long", "content": text})["items"][0]["source_id"]
    read_sources(runtime)

    most = agent.call(
        "get_source", project_id=project, source_id=source_id, limit=MAX_TEXT_LIMIT
    ).data
    past = agent.call("get_source", project_id=project, source_id=source_id, offset=10**6).data

    assert len(most["text"]) == MAX_TEXT_LIMIT
    assert most["truncated"] is True
    assert (past["text"], past["truncated"], past["total_chars"]) == ("", False, len(text))


@pytest.mark.parametrize("arguments", [{"limit": 50_001}, {"limit": 0}, {"offset": -1}])
def test_get_source_refuses_a_range_outside_its_schema_and_does_not_cut_it_quietly(
    agent: Agent, arguments: dict[str, int]
) -> None:
    refused = agent.call("get_source", project_id="p", source_id="s", **arguments)

    assert refused.is_error is True
    assert next(iter(arguments)) in refused.text


def test_get_source_has_no_text_to_give_before_it_has_been_read(agent: Agent) -> None:
    project = _project(agent)
    source_id = _import(agent, project, {"title": "Notes", "content": NOTES})["items"][0][
        "source_id"
    ]

    waiting = agent.call("get_source", project_id=project, source_id=source_id)

    assert waiting.is_error is False
    assert (waiting.data["status"], waiting.data["text"], waiting.data["total_chars"]) == (
        "processing",
        "",
        0,
    )


def test_get_source_says_why_a_file_has_no_text(agent: Agent, runtime: Runtime) -> None:
    project = _project(agent)
    upload_id = agent.upload("scan.pdf", b"not really a pdf").json()["upload_id"]
    source_id = _import(agent, project, {"title": "Scan", "upload_id": upload_id})["items"][0][
        "source_id"
    ]
    read_sources(runtime)

    found = agent.call("get_source", project_id=project, source_id=source_id).data

    assert (found["status"], found["text"], found["format"]) == ("unreadable", "", "pdf")
    assert found["status_detail"]


def test_an_unknown_project_or_source_is_told_with_what_to_call(
    agent: Agent, agent2: Agent
) -> None:
    mine = _project(agent)
    source_id = _import(agent, mine, {"title": "Notes", "content": NOTES})["items"][0]["source_id"]

    no_project = "Error executing tool {}: No project with that id. Call list_projects."
    no_source = (
        "Error executing tool get_source: "
        "No source with that id in this project. Call list_sources."
    )
    absent = agent.call("list_sources", project_id="nope")
    foreign = agent2.call("list_sources", project_id=mine)
    foreign_source = agent2.call("get_source", project_id=mine, source_id=source_id)
    unknown = agent.call("get_source", project_id=mine, source_id="nope")

    assert absent.text == foreign.text == no_project.format("list_sources")
    assert foreign_source.text == no_project.format("get_source")
    assert unknown.text == no_source
    assert unknown.is_error is True


def test_a_source_of_another_project_is_not_found_through_this_one(agent: Agent) -> None:
    one, other = _project(agent, "One"), _project(agent, "Other")
    source_id = _import(agent, one, {"title": "Notes", "content": NOTES})["items"][0]["source_id"]

    found = agent.call("get_source", project_id=other, source_id=source_id)

    assert found.is_error is True
    assert "No source with that id in this project" in found.text


def test_a_call_with_arguments_that_do_not_fit_is_an_error_a_program_can_read(
    agent: Agent,
) -> None:
    missing = agent.call("create_project")
    too_many = agent.call(
        "preview_source_import",
        project_id="p",
        sources=[{"title": f"s{n}", "content": "x"} for n in range(51)],
    )
    none = agent.call("preview_source_import", project_id="p", sources=[])

    assert missing.is_error and "title" in missing.text
    assert too_many.is_error and "50" in too_many.text
    assert none.is_error


def test_an_unknown_tool_is_an_error_and_not_a_crash(agent: Agent) -> None:
    unknown = agent.call("delete_project", project_id="x")

    assert unknown.is_error is True
    assert "delete_project" in unknown.text
    assert "Traceback" not in unknown.text


# ---------------------------------------------------------------- a database that is busy


def _held_database(*_arguments: Any) -> Any:
    raise OperationalError("SELECT 1", {}, Exception("database is locked"))


def test_a_busy_database_is_told_with_the_sentence_the_routes_give(
    agent: Agent, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("groundscribe.mcp_server.tools.ProjectLibrary.owned_by", _held_database)

    busy = agent.call("list_projects")

    assert busy.is_error is True
    assert busy.text == f"Error executing tool list_projects: {BUSY_DETAIL}"


async def test_a_database_error_that_waiting_does_not_cure_is_not_called_busy() -> None:
    def broken() -> None:
        raise OperationalError("SELECT 1", {}, Exception("no such table: projects"))

    with pytest.raises(OperationalError):
        await run(broken)


async def test_a_refusal_of_the_domain_is_its_own_sentence() -> None:
    def refused() -> None:
        raise InvalidInput("Say it again.")

    with pytest.raises(ToolError, match=r"Say it again\."):
        await run(refused)
