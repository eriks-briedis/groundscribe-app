"""What is sent to the model endpoint: the documented material, and nothing of anyone else.

The docs (``models.md``, ``claims.md``, ``drafting.md``, ``comments.md``) say what
each call carries. Each feature is run in a world that holds what must not go:
the writer's own account names, a second project of theirs and another user's
project, each with text that would be found if the selection were wrong. Every
payload a call was made with is then read.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

import httpx
import pytest

from account_helpers import Browser, enrol
from checking_helpers import (
    CHECK,
    DETECT,
    PASSED,
    add_source,
    answer,
    check,
    nothing_new,
    supports,
)
from claim_helpers import CLAIM, Article
from connection_helpers import Clients, probed, saved, working_endpoint
from document_helpers import claimed, comment, doc, heading, paragraph, text
from drafting_helpers import DRAFT, draft, say
from editing_helpers import FIRST, PROPOSE, SENTENCE, TITLE, edit, put
from groundscribe.app.runtime import Runtime
from groundscribe.jobs.enums import JobStatus
from groundscribe.llm.protocol import LLMRequest
from hostile_endpoints import FAILURES
from revision_helpers import NOTE_ONE, REVISE, put_note, revise
from revision_helpers import say as say_revision
from secret_scan import MODEL_KEY
from source_helpers import extraction_worker, pasted, uploaded
from streaming_helpers import StreamingClient

LOGIN = "ada-lovelace-login"
DISPLAY_NAME = "Ada Quillfeather"
OTHER_LOGIN = "grace-hopper-login"
OTHER_DISPLAY_NAME = "Grace Marblewood"

IN_THE_ARTICLE = "ARTICLE-ONLY-MARKER the cache was warm"
DRAFT_SAMPLE = "DRAFT-SAMPLE-MARKER how the writer sounds"
SECOND_PROJECT = "SECOND-PROJECT-MARKER"
OTHER_USERS = "OTHER-USERS-MARKER"
#: Source text that would be the best match for the claim, were another project searched.
LURE = "Suite: retrieval-v2. 6 of 10 tests passed."

EMAIL_LIKE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


@dataclass
class World:
    writer: Browser
    article: Article
    runtime: Runtime
    #: What must be in none of the payloads.
    foreign: list[str]


async def _project_with(
    browser: Browser, runtime: Runtime, marker: str, title: str
) -> tuple[Article, list[str]]:
    article = Article(browser, runtime, doc(heading(1, title), paragraph(2, f"{marker} {LURE}")))
    pasted(browser, article.project_id, "notes.md", f"{marker} {LURE}")
    await extraction_worker(runtime).run_until_idle()
    return article, [marker]


@pytest.fixture
async def world(admin: Browser, new_browser: Any, check_runtime: Runtime) -> World:
    writer, other = new_browser(), new_browser()
    me = enrol(admin, writer, login=LOGIN, display_name=DISPLAY_NAME)
    enrol(admin, other, login=OTHER_LOGIN, display_name=OTHER_DISPLAY_NAME)
    document = doc(
        heading(1, TITLE),
        claimed(2, CLAIM, PASSED, before="We reran the suite: "),
        paragraph(3, text(SENTENCE, comment(FIRST)), f". {IN_THE_ARTICLE}."),
    )
    article = Article(writer, check_runtime, document)
    saved(writer, api_key=MODEL_KEY)
    await add_source(article)
    uploaded(writer, article.project_id, "earlier.md", DRAFT_SAMPLE.encode(), role="draft")
    await extraction_worker(check_runtime).run_until_idle()
    assert put(article).status_code == 201
    _, second = await _project_with(writer, check_runtime, SECOND_PROJECT, "Another article")
    _, others = await _project_with(other, check_runtime, OTHER_USERS, "Their article")
    names = [
        LOGIN,
        DISPLAY_NAME,
        OTHER_LOGIN,
        OTHER_DISPLAY_NAME,
        me["id"],
        article.project_id,
        article.id,
    ]
    return World(writer, article, check_runtime, [*names, *second, *others])


def _sent(client: StreamingClient) -> list[tuple[str, str]]:
    """Every call that was made, by what it was for, with all that was in it."""
    return [
        (request.call_key, _whole(request))
        for request in [*client.received_requests, *client.streams]
    ]


def _whole(request: LLMRequest) -> str:
    return json.dumps(request.model_dump(mode="json"), ensure_ascii=False)


def _nobody_elses(world: World, calls: list[tuple[str, str]]) -> None:
    assert calls
    for call_key, payload in calls:
        for foreign in world.foreign:
            assert foreign not in payload, f"{foreign!r} was sent in the {call_key} call"
        assert not EMAIL_LIKE.findall(payload), f"something like an e-mail address in {call_key}"
        assert MODEL_KEY not in payload


# ---------------------------------------------------------------- checking claims


async def test_a_check_sends_the_article_to_find_claims_and_claims_with_passages_to_judge_them(
    world: World, drafter: StreamingClient
) -> None:
    nothing_new(drafter)
    answer(drafter, supports("C1"))

    job = await check(world.runtime, world.article, "all")

    assert job.status is JobStatus.SUCCEEDED
    calls = dict(_sent(drafter))
    _nobody_elses(world, list(calls.items()))
    finding, judging = calls[DETECT], calls[CHECK]
    assert IN_THE_ARTICLE in finding
    assert LURE not in finding and "Failed: Q3" not in finding
    assert PASSED in judging and "Suite: retrieval-v2" in judging
    assert DRAFT_SAMPLE not in finding + judging
    assert IN_THE_ARTICLE not in judging


# ---------------------------------------------------------------- drafting


async def test_a_draft_sends_the_brief_and_the_sources_and_nothing_of_the_article(
    world: World, drafter: StreamingClient
) -> None:
    say(drafter)

    job = await draft(
        world.runtime,
        world.writer,
        world.article.project,
        pointers="Why the eval failed",
        notes="Keep it short",
        reader="Engineers",
        voice="Plain",
    )

    assert job.status is JobStatus.SUCCEEDED
    calls = _sent(drafter)
    _nobody_elses(world, calls)
    ((call_key, payload),) = calls
    assert call_key == DRAFT
    for given in ("Why the eval failed", "Keep it short", "Engineers", "Plain"):
        assert given in payload
    assert "Failed: Q3" in payload and DRAFT_SAMPLE in payload
    assert IN_THE_ARTICLE not in payload and SENTENCE not in payload


# ---------------------------------------------------------------- revising the whole article


async def test_a_revision_sends_the_notes_the_whole_article_and_the_sources_and_nothing_else(
    world: World, drafter: StreamingClient
) -> None:
    assert put_note(world.article, body="Open with the NOTE-MARKER result.").status_code == 201
    say_revision(drafter, f"A new opening.\n\n{IN_THE_ARTICLE}.\n===NOTE===\nDone.")

    job = await revise(world.runtime, world.article)

    assert job.status is JobStatus.SUCCEEDED
    calls = _sent(drafter)
    _nobody_elses(world, calls)
    ((call_key, payload),) = calls
    assert call_key == REVISE
    assert "NOTE-MARKER" in payload
    assert IN_THE_ARTICLE in payload and SENTENCE in payload and PASSED in payload
    assert "Failed: Q3" in payload, "the sources are sent"
    assert DRAFT_SAMPLE not in payload, "the writer's earlier drafts are not evidence"
    assert FIRST not in payload and CLAIM not in payload, "ids of marks are not sent"
    assert "b000000003" not in payload, "ids of blocks are not sent"
    assert NOTE_ONE not in payload, "the id of the note is not sent"


# ---------------------------------------------------------------- comments fixed by the model


async def test_fixing_comments_sends_the_passage_the_article_and_passages_of_the_sources(
    world: World, drafter: StreamingClient
) -> None:
    drafter.script_response(
        PROPOSE, {"replacement": "6 of 10 tests passed", "note": None, "elsewhere": []}
    )

    job = await edit(world.runtime, world.article)

    assert job.status is JobStatus.SUCCEEDED
    calls = _sent(drafter)
    _nobody_elses(world, calls)
    ((_, payload),) = calls
    assert "Make this shorter." in payload and SENTENCE in payload and IN_THE_ARTICLE in payload
    assert "Suite: retrieval-v2" in payload
    assert FIRST not in payload and "b000000003" not in payload, "ids of marks are not sent"


# ---------------------------------------------------------------- on the wire


@pytest.mark.parametrize("feature", ["check", "draft", "fix", "revise"])
async def test_what_goes_over_the_wire_is_the_documented_request_and_the_key_in_one_header(
    world: World, monkeypatch: pytest.MonkeyPatch, feature: str
) -> None:
    endpoint = Clients(FAILURES["rejected key, as json"])
    monkeypatch.setattr("groundscribe.connections.targets.build_client", endpoint)
    if feature == "check":
        await check(world.runtime, world.article, "all")
    elif feature == "draft":
        await draft(world.runtime, world.writer, world.article.project, pointers="Why")
    elif feature == "revise":
        assert put_note(world.article).status_code == 201
        await revise(world.runtime, world.article)
    else:
        await edit(world.runtime, world.article)

    request: httpx.Request = endpoint.requests[0]
    body = json.loads(request.content)
    assert (request.method, request.url.path) == ("POST", "/v1/chat/completions")
    assert set(body) <= {
        "model",
        "messages",
        "max_completion_tokens",
        "temperature",
        "response_format",
        "stream",
        "stream_options",
        "reasoning_effort",
    }
    assert all(set(message) == {"role", "content"} for message in body["messages"])
    assert {message["role"] for message in body["messages"]} <= {"system", "user", "assistant"}
    assert set(request.headers) <= {
        "host",
        "accept",
        "accept-encoding",
        "connection",
        "user-agent",
        "content-type",
        "content-length",
        "authorization",
    }
    assert request.headers["authorization"] == f"Bearer {MODEL_KEY}"
    everything_else = request.content.decode() + str(request.url)
    assert MODEL_KEY not in everything_else
    for foreign in world.foreign:
        assert foreign not in everything_else


def test_a_connection_test_sends_a_few_fixed_probes_and_the_key_in_one_header(
    world: World, clients: Clients
) -> None:
    clients.handler = working_endpoint

    probed(world.writer, api_key=MODEL_KEY)

    assert clients.requests
    for request in clients.requests:
        sent = request.content.decode() + str(request.url)
        assert MODEL_KEY not in sent
        assert request.headers["authorization"] == f"Bearer {MODEL_KEY}"
        assert set(request.headers) <= {"host", "accept", "accept-encoding", "connection"} | {
            "user-agent",
            "content-type",
            "content-length",
            "authorization",
        }
        for foreign in world.foreign:
            assert foreign not in sent
        assert not EMAIL_LIKE.findall(sent)
        assert len(sent) < 2_000
