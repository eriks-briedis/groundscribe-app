"""The propose_edits job, end to end against a scripted model."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from sqlalchemy import select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from account_helpers import Browser
from checking_helpers import HookedClient, add_source, serve
from claim_helpers import Article
from connection_helpers import KEY_UNREADABLE, Clients, lose_the_keys, refusing, saved
from document_helpers import comment as mark
from document_helpers import doc, heading, paragraph, table
from document_helpers import text as run
from editing_helpers import (
    FIRST,
    LAST,
    PROPOSE,
    SECOND,
    SENTENCE,
    THIRD,
    TITLE,
    answer,
    comment_status,
    commented,
    decide,
    edit,
    edit_jobs,
    editing_worker,
    elsewhere,
    events_of,
    fix,
    listing,
    marked,
    proposal_rows,
    put,
    script,
)
from groundscribe.app.runtime import Runtime
from groundscribe.comments.enums import CommentStatus, ProposalStatus
from groundscribe.comments.models import Comment
from groundscribe.comments.proposals import STALE_ERROR
from groundscribe.db import create_engine
from groundscribe.document import Document
from groundscribe.editing import material
from groundscribe.editing.request import PROPOSE_EDITS
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.jobs.worker import JobContext, JobOutcome, Worker
from groundscribe.llm.endpoint import MODEL_ENDPOINTS_ENV
from groundscribe.llm.errors import LLMContextOverflow
from groundscribe.llm.fake import FakeLLMClient, InjectableFailure
from groundscribe.llm.protocol import LLMRequest, LLMResponse
from groundscribe.provenance.enums import OperationStatus
from groundscribe.provenance.models import ModelInvocation, Operation
from job_helpers import transactions
from log_helpers import Captured

# Word for word as the web app matches it (frontend/src/screens/editor/comments/cards.ts).
IN_A_TABLE = (
    "The commented text is in a table, which the model does not change. Change the table by hand."
)
UNEXPECTED = "The edits stopped because of an unexpected error. Try again."
NO_MARK = "The commented text is no longer in the article."
NO_CHANGE = "The model proposed no change. Reword the comment and try again."
UNUSABLE = "The model's answer could not be used. Try again."
SHORTER = "6 of 10 tests passed"


def two_groups() -> Document:
    """``FIRST`` and ``SECOND`` mark one passage together; ``THIRD`` marks another."""
    return doc(
        heading(1, TITLE),
        paragraph(
            2,
            "Intro. ",
            run(SENTENCE, mark(FIRST), mark(SECOND)),
            ". Closing words.",
        ),
        paragraph(3, run(LAST, mark(THIRD))),
    )


def across_blocks() -> Document:
    """``FIRST`` marks the end of one paragraph and the start of the next."""
    return doc(
        heading(1, TITLE),
        paragraph(2, "Intro ", run("end", mark(FIRST))),
        paragraph(3, run("start", mark(FIRST)), " tail."),
        paragraph(4, LAST),
    )


async def _started(
    writer: Browser,
    runtime: Runtime,
    document: Document,
    *ids: str,
    bodies: dict[str, str] | None = None,
) -> Article:
    article = await commented(writer, runtime, document, *ids)
    for comment_id, body in (bodies or {}).items():
        assert put(article, comment_id, body).status_code == 200
    return article


def _proposals(article: Article) -> list[dict[str, Any]]:
    """The proposals shown, an answer first and then the suggestions, by their comments.

    A test's clock stands still, so proposals made in one run carry one time and
    the listing cannot tell their order.
    """
    return sorted(
        listing(article)["proposals"], key=lambda item: (not item["in_scope"], item["comment_ids"])
    )


def _prompts(client: FakeLLMClient) -> list[str]:
    return [request.user_text() for request in client.received_requests]


# ---------------------------------------------------------------- the acceptance case


async def test_comments_become_proposals_for_their_passages_and_overlapping_ones_share_one(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(
        writer,
        check_runtime,
        two_groups(),
        FIRST,
        SECOND,
        THIRD,
        bodies={FIRST: "Make it shorter.", SECOND: "Keep the figure.", THIRD: "Say it plainly."},
    )
    script(model, answer(SHORTER, "Cut the opening."), answer("The reranker was off."))

    job = await edit(check_runtime, article)

    assert (job.status, job.result) == (
        JobStatus.SUCCEEDED,
        {"proposed": 3, "failed": 0, "skipped": 0, "stale": 0},
    )
    first, second = _proposals(article)
    assert (first["comment_ids"], first["in_scope"], first["status"]) == (
        [FIRST, SECOND],
        True,
        "pending",
    )
    assert first["target"] == {
        "kind": "range",
        "block_id": "b000000002",
        "start": 7,
        "end": 48,
        "quote": SENTENCE,
        "code": False,
    }
    assert (first["original"], first["replacement"], first["note"]) == (
        SENTENCE,
        SHORTER,
        "Cut the opening.",
    )
    assert (first["job_id"], first["revision_ordinal"], first["unverified_figures"]) == (
        job.id,
        1,
        [],
    )
    assert (second["comment_ids"], second["target"]["block_id"]) == ([THIRD], "b000000003")
    assert [item["status"] for item in listing(article)["comments"]] == ["proposed"] * 3
    assert all(item["error"] is None for item in listing(article)["comments"])
    one, two = _prompts(model)
    assert "1. Make it shorter.\n" in one and "2. Keep the figure.\n" in one
    assert "Say it plainly." in two and "Keep the figure." not in two
    assert "Intro. <passage>" in one and "RangeEdit" in one


async def test_the_job_reports_its_progress_and_what_it_proposed(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, two_groups(), FIRST, SECOND, THIRD)
    script(model, answer(SHORTER), answer("Shorter."))

    job = await edit(check_runtime, article)

    shown = _proposals(article)
    assert [name for name, _ in events_of(check_runtime, job.id)] == [
        "job.claimed",
        "edits.proposed",
        "edits.progress",
        "edits.proposed",
        "edits.progress",
        "edits.done",
        "job.completed",
    ]
    events = events_of(check_runtime, job.id)
    assert events[1][1] == {"proposal_ids": [shown[0]["id"]], "comment_ids": [FIRST, SECOND]}
    assert events[3][1] == {"proposal_ids": [shown[1]["id"]], "comment_ids": [THIRD]}
    assert (events[2][1], events[4][1]) == ({"done": 1, "total": 2}, {"done": 2, "total": 2})
    assert events[5][1] == job.result
    assert events[6][1] == {"result": job.result}
    assert "edits.done" in writer.get(f"/jobs/{job.id}/events").text


async def test_the_state_of_the_run_reports_it_when_it_has_ended(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    script(model, answer(SHORTER))

    job = await edit(check_runtime, article)

    last = listing(article)["run"]["last"]
    assert (last["job_id"], last["status"], last["proposed"], last["error"]) == (
        job.id,
        "succeeded",
        1,
        None,
    )


async def test_a_passage_across_blocks_is_answered_with_block_markdown_for_those_blocks(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, across_blocks(), FIRST)
    script(model, answer("One merged paragraph.\n\n## And a heading", "Merged."))

    job = await edit(check_runtime, article)

    assert job.result["proposed"] == 1
    (found,) = _proposals(article)
    assert found["target"] == {
        "kind": "blocks",
        "block_ids": ["b000000002", "b000000003"],
        "quote": "Intro end\n\nstart tail.",
        "in_place": False,
    }
    assert (found["original"], found["replacement"]) == (
        "Intro end\n\nstart tail.",
        "One merged paragraph.\n\n## And a heading",
    )
    assert "BlocksEdit" in _prompts(model)[0]


# ---------------------------------------------------------------- what is verified


async def test_a_replacement_equal_to_the_passage_is_no_proposal_and_the_comment_says_so(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    script(model, answer(SENTENCE))

    job = await edit(check_runtime, article)

    assert (job.status, job.result) == (
        JobStatus.SUCCEEDED,
        {"proposed": 0, "failed": 1, "skipped": 0, "stale": 0},
    )
    assert _proposals(article) == []
    assert (comment_status(article)["status"], comment_status(article)["error"]) == (
        "pending",
        NO_CHANGE,
    )
    assert "edits.proposed" not in [name for name, _ in events_of(check_runtime, job.id)]


async def test_suggestions_for_other_places_are_kept_when_their_quote_is_found_once_outside(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient, captured: Captured
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    script(
        model,
        answer(
            SHORTER,
            None,
            [
                elsewhere(LAST, "The reranker was off in this run.", "It now says 'in'."),
                elsewhere("a sentence nobody wrote", "x"),
            ],
        ),
    )

    job = await edit(check_runtime, article)

    assert job.result["proposed"] == 1
    here, there = _proposals(article)
    assert (here["in_scope"], there["in_scope"]) == (True, False)
    assert there["comment_ids"] == [FIRST]
    assert there["target"] == {
        "kind": "range",
        "block_id": "b000000003",
        "start": 0,
        "end": len(LAST),
        "quote": LAST,
        "code": False,
    }
    assert (there["original"], there["replacement"], there["note"]) == (
        LAST,
        "The reranker was off in this run.",
        "It now says 'in'.",
    )
    assert comment_status(article)["status"] == "proposed"
    events = dict(events_of(check_runtime, job.id))
    assert events["edits.proposed"]["proposal_ids"] == [here["id"], there["id"]]
    dropped = [line for line in captured.lines() if line["event"] == "edits.suggestions_dropped"]
    assert [line["dropped"] for line in dropped] == [1]


async def test_a_suggestion_alone_is_kept_when_the_passage_needs_no_change(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    script(model, answer(SENTENCE, None, [elsewhere(LAST, "The reranker was off in this run.")]))

    job = await edit(check_runtime, article)

    assert job.result == {"proposed": 0, "failed": 1, "skipped": 0, "stale": 0}
    (suggestion,) = _proposals(article)
    assert suggestion["in_scope"] is False
    assert comment_status(article)["error"] == NO_CHANGE
    assert events_of(check_runtime, job.id)[1][0] == "edits.proposed"


async def test_figures_the_text_the_comment_and_the_sources_do_not_state_are_listed(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    script(model, answer("9 of 10 tests passed in 3 runs"))

    await edit(check_runtime, article)

    (found,) = _proposals(article)
    assert found["unverified_figures"] == ["9", "3"]


async def test_an_empty_replacement_deletes_the_passage(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    script(model, answer("", "Removed it."))

    await edit(check_runtime, article)

    (found,) = _proposals(article)
    assert (found["replacement"], found["note"]) == ("", "Removed it.")


async def test_an_answer_that_does_not_fit_its_schema_is_sent_back_once_and_then_used(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    script(model, answer("# A heading is not inline"), answer(SHORTER))

    job = await edit(check_runtime, article)

    assert job.result["proposed"] == 1
    assert len(model.received_requests) == 2
    assert "one paragraph" in model.received_requests[1].user_text()


@pytest.mark.parametrize(
    ("scripted", "sentence"),
    [
        ("invalid", UNUSABLE),
        ("heading", UNUSABLE),
        (
            "truncated",
            "The model ran out of room before it finished this edit. "
            "Try again, or comment on a shorter passage.",
        ),
        ("refused", "The model declined to write this edit. Reword the comment and try again."),
    ],
)
async def test_a_group_whose_answer_cannot_be_used_fails_alone_and_the_run_goes_on(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient, scripted: str, sentence: str
) -> None:
    article = await _started(writer, check_runtime, two_groups(), FIRST, SECOND, THIRD)
    if scripted == "invalid":
        for _ in range(3):
            model.script_text(PROPOSE, "this is not json")
    elif scripted == "heading":
        script(model, *[answer("# Not inline")] * 3)
    elif scripted == "truncated":
        model.script_truncated(PROPOSE, '{"replacement": "6 of')
    else:
        model.script_refusal(PROPOSE, "I will not do that.")
    script(model, answer("Shorter."))

    job = await edit(check_runtime, article)

    assert (job.status, job.result) == (
        JobStatus.SUCCEEDED,
        {"proposed": 1, "failed": 2, "skipped": 0, "stale": 0},
    )
    found = {item["id"]: item for item in listing(article)["comments"]}
    assert [(found[i]["status"], found[i]["error"]) for i in (FIRST, SECOND)] == [
        ("pending", sentence)
    ] * 2
    assert (found[THIRD]["status"], found[THIRD]["error"]) == ("proposed", None)
    assert [item["comment_ids"] for item in _proposals(article)] == [[THIRD]]
    assert dict(events_of(check_runtime, job.id))["edits.progress"] == {"done": 2, "total": 2}


async def test_a_group_that_failed_tells_only_the_comments_that_are_still_as_they_were_read(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    article = await _started(writer, check_runtime, two_groups(), FIRST, SECOND)
    reworded: list[bool] = []

    def hook(request: LLMRequest) -> None:
        if not reworded:
            reworded.append(True)
            assert put(article, FIRST, "Reworded.").status_code == 200

    client = HookedClient(hook)
    serve(monkeypatch, client)
    for _ in range(3):
        client.script_text(PROPOSE, "this is not json")

    await edit(check_runtime, article)

    assert (comment_status(article, FIRST)["error"], comment_status(article, SECOND)["error"]) == (
        None,
        UNUSABLE,
    )


async def test_a_passage_too_long_to_rewrite_is_not_sent_and_its_comment_says_so(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    monkeypatch.setattr(material, "MAX_SCOPE_CHARS", 10)

    job = await edit(check_runtime, article)

    assert job.result == {"proposed": 0, "failed": 1, "skipped": 0, "stale": 0}
    assert comment_status(article)["error"] == (
        "The commented text is too long to rewrite in one go. Comment on a shorter passage."
    )
    assert model.received_requests == ()


def _commented_cell(document: Document, comment_id: str, value: str) -> Document:
    """``document`` with the first data cell of its table holding ``value``, marked as a comment."""
    document["content"][2]["content"][1]["content"][0]["content"] = [run(value, mark(comment_id))]
    return document


async def test_a_comment_in_a_table_is_not_sent_and_says_tables_are_changed_by_hand(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    document = _commented_cell(
        doc(
            heading(1, TITLE),
            paragraph(2, "Intro. ", run(SENTENCE, mark(FIRST)), ". Closing words."),
            table(1, ["Suite", "Passed"], ["", "6 of 10"]),
        ),
        SECOND,
        "retrieval-v2",
    )
    article = await _started(writer, check_runtime, document, FIRST)
    assert put(article, SECOND, "Spell it out.", quote="retrieval-v2").status_code == 201
    script(model, answer(SHORTER))

    job = await edit(check_runtime, article)

    assert job.result == {"proposed": 1, "failed": 1, "skipped": 0, "stale": 0}
    assert comment_status(article, SECOND)["error"] == IN_A_TABLE
    assert comment_status(article, SECOND)["status"] == "pending"
    (prompt,) = _prompts(model)
    assert "| Suite | Passed |\n| --- | --- |\n| retrieval-v2 | 6 of 10 |" in prompt
    assert [item["comment_ids"] for item in _proposals(article)] == [[FIRST]]


async def test_a_passage_that_moved_into_a_table_during_the_call_is_stored_out_of_date(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    moved = _commented_cell(
        doc(heading(1, TITLE), paragraph(2, "Intro."), table(1, ["Suite"], [""])), FIRST, SENTENCE
    )
    client = _saves_while_the_model_thinks(article, moved)
    serve(monkeypatch, client)
    script(client, answer(SHORTER))

    job = await edit(check_runtime, article)

    assert job.result == {"proposed": 0, "failed": 0, "skipped": 0, "stale": 1}
    (found,) = _proposals(article)
    assert (found["status"], found["target"]["block_id"]) == ("stale", "b000000002")


async def test_asking_again_replaces_the_suggestions_an_earlier_run_left_for_the_comment(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    suggestion = [elsewhere(LAST, "The reranker was off in this run.")]
    script(model, answer(SHORTER, None, suggestion))
    await edit(check_runtime, article)
    first, second = _proposals(article)
    assert decide(article, (first["id"], "rejected")).status_code == 200
    script(model, answer("Shorter still.", None, suggestion))

    await edit(check_runtime, article)

    assert proposal_rows(check_runtime)[second["id"]] is ProposalStatus.REJECTED
    assert [(item["in_scope"], item["status"]) for item in _proposals(article)] == [
        (True, "pending"),
        (False, "pending"),
    ]


# ---------------------------------------------------------------- what changed meanwhile


def _saves_while_the_model_thinks(article: Article, document: Document) -> HookedClient:
    saved_once: list[bool] = []

    def hook(request: LLMRequest) -> None:
        if not saved_once:
            saved_once.append(True)
            article.save(document, checkpoint=True)

    return HookedClient(hook)


async def test_a_proposal_for_text_that_changed_meanwhile_is_stored_out_of_date(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    client = _saves_while_the_model_thinks(
        article, marked(FIRST, sentence="We ran the suite and 7 of 10 tests passed")
    )
    serve(monkeypatch, client)
    script(client, answer(SHORTER))

    job = await edit(check_runtime, article)

    assert job.result == {"proposed": 0, "failed": 0, "skipped": 0, "stale": 1}
    (found,) = _proposals(article)
    assert (found["status"], found["revision_ordinal"]) == ("stale", 1)
    assert (comment_status(article)["status"], comment_status(article)["error"]) == (
        "pending",
        STALE_ERROR,
    )
    assert events_of(check_runtime, job.id)[1][0] == "edits.proposed"


async def test_a_proposal_for_a_block_that_is_gone_is_stored_out_of_date(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    article = await _started(writer, check_runtime, across_blocks(), FIRST)
    client = _saves_while_the_model_thinks(
        article, doc(heading(1, TITLE), paragraph(2, "Intro ", run("end", mark(FIRST))))
    )
    serve(monkeypatch, client)
    script(client, answer("Merged."))

    job = await edit(check_runtime, article)

    assert job.result["stale"] == 1
    assert [item["status"] for item in _proposals(article)] == ["stale"]


async def test_a_suggestion_for_text_that_changed_meanwhile_is_dropped_and_the_proposal_kept(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    changed = doc(
        heading(1, TITLE),
        paragraph(2, "Intro. ", run(SENTENCE, mark(FIRST)), ". Closing words."),
        paragraph(3, "The reranker was on for this run."),
    )
    client = _saves_while_the_model_thinks(article, changed)
    serve(monkeypatch, client)
    script(client, answer(SHORTER, None, [elsewhere(LAST, "The reranker was off in this run.")]))

    job = await edit(check_runtime, article)

    assert job.result["proposed"] == 1
    assert [item["in_scope"] for item in _proposals(article)] == [True]


async def test_a_stale_proposal_does_not_keep_a_suggestion_whose_text_changed_too(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    changed = doc(
        heading(1, TITLE),
        paragraph(2, "Intro. ", run("Another sentence", mark(FIRST)), ". Closing words."),
        paragraph(3, "The reranker was on for this run."),
    )
    client = _saves_while_the_model_thinks(article, changed)
    serve(monkeypatch, client)
    script(client, answer(SHORTER, None, [elsewhere(LAST, "The reranker was off in this run.")]))

    await edit(check_runtime, article)

    assert [item["status"] for item in _proposals(article)] == ["stale"]


async def test_a_comment_reworded_during_the_call_is_not_answered_with_the_old_words(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    reworded: list[bool] = []

    def hook(request: LLMRequest) -> None:
        if not reworded:
            reworded.append(True)
            assert put(article, FIRST, "Different words.").status_code == 200

    client = HookedClient(hook)
    serve(monkeypatch, client)
    script(client, answer(SHORTER))

    job = await edit(check_runtime, article)

    assert job.result == {"proposed": 0, "failed": 0, "skipped": 1, "stale": 0}
    assert _proposals(article) == []
    assert (comment_status(article)["body"], comment_status(article)["status"]) == (
        "Different words.",
        "pending",
    )


async def test_a_comment_removed_during_the_call_is_not_answered(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)

    def hook(request: LLMRequest) -> None:
        writer.delete(f"{article.path}/comments/{FIRST}")

    client = HookedClient(hook)
    serve(monkeypatch, client)
    script(client, answer(SHORTER))

    job = await edit(check_runtime, article)

    assert job.result["skipped"] == 1
    assert proposal_rows(check_runtime) == {}


async def test_a_comment_whose_text_left_the_article_during_the_call_is_not_answered(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    client = _saves_while_the_model_thinks(article, doc(paragraph(1, "Nothing marked now.")))
    serve(monkeypatch, client)
    script(client, answer(SHORTER))

    job = await edit(check_runtime, article)

    assert job.result["skipped"] == 1
    assert proposal_rows(check_runtime) == {}


async def test_a_project_deleted_during_the_call_ends_the_run_with_nothing_stored(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)

    def hook(request: LLMRequest) -> None:
        assert writer.delete(f"/projects/{article.project_id}").status_code == 204

    client = HookedClient(hook)
    serve(monkeypatch, client)
    script(client, answer(SHORTER))
    asked = fix(article)

    await editing_worker(check_runtime).run_until_idle()

    with check_runtime.read_transaction() as session:
        job = session.get_one(Job, asked.json()["job_id"])
    assert (job.status, job.project_id) == (JobStatus.CANCELLED, None)
    assert proposal_rows(check_runtime) == {}


async def test_an_article_deleted_during_the_call_cancels_the_run_with_nothing_stored(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)

    def hook(request: LLMRequest) -> None:
        assert writer.delete(article.path).status_code == 204

    client = HookedClient(hook)
    serve(monkeypatch, client)
    script(client, answer(SHORTER))
    asked = fix(article)

    await editing_worker(check_runtime).run_until_idle()

    with check_runtime.read_transaction() as session:
        job = session.get_one(Job, asked.json()["job_id"])
    assert (job.status, job.article_id) == (JobStatus.CANCELLED, None)
    assert proposal_rows(check_runtime) == {}


async def test_a_comment_whose_mark_is_not_in_the_saved_article_is_told_so_and_counts_as_failed(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, doc(paragraph(1, "No marks yet.")), FIRST)

    job = await edit(check_runtime, article)

    assert (job.status, job.result) == (
        JobStatus.SUCCEEDED,
        {"proposed": 0, "failed": 1, "skipped": 0, "stale": 0},
    )
    assert (comment_status(article)["status"], comment_status(article)["error"]) == (
        "pending",
        NO_MARK,
    )
    assert model.received_requests == ()
    assert [name for name, _ in events_of(check_runtime, job.id)] == [
        "job.claimed",
        "edits.done",
        "job.completed",
    ]


async def test_a_missing_mark_does_not_stop_the_comments_that_are_marked(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    assert put(article, SECOND).status_code == 201
    script(model, answer(SHORTER))

    job = await edit(check_runtime, article)

    assert job.result == {"proposed": 1, "failed": 1, "skipped": 0, "stale": 0}
    assert comment_status(article, SECOND)["error"] == NO_MARK
    assert comment_status(article, FIRST)["status"] == "proposed"


async def test_comments_that_stopped_waiting_before_the_job_ran_are_left_alone(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    asked = fix(article).json()["job_id"]
    with check_runtime.transaction() as session:
        session.get_one(Comment, (article.id, FIRST)).status = CommentStatus.PROPOSED

    await editing_worker(check_runtime).run_until_idle()

    (job,) = edit_jobs(check_runtime, article.id)
    assert (job.id, job.status, job.result) == (
        asked,
        JobStatus.SUCCEEDED,
        {"proposed": 0, "failed": 0, "skipped": 0, "stale": 0},
    )
    assert model.received_requests == ()


# ---------------------------------------------------------------- when the endpoint fails


async def test_a_failure_of_the_endpoint_stops_the_run_and_keeps_the_groups_already_stored(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, two_groups(), FIRST, SECOND, THIRD)
    script(model, answer(SHORTER))
    model.script_failure(PROPOSE, InjectableFailure.AUTHENTICATION)

    job = await edit(check_runtime, article)

    sentence = "The edits stopped: injected LLM failure: authentication."
    assert (job.status, job.error_message) == (JobStatus.FAILED, sentence)
    assert [item["comment_ids"] for item in _proposals(article)] == [[FIRST, SECOND]]
    assert [item["status"] for item in listing(article)["comments"]] == [
        "proposed",
        "proposed",
        "pending",
    ]
    assert comment_status(article, THIRD)["error"] is None
    assert dict(events_of(check_runtime, job.id))["job.failed"] == {
        "error_type": "EditsStopped",
        "error_message": sentence,
    }
    last = listing(article)["run"]["last"]
    assert (last["status"], last["error"], last["proposed"]) == ("failed", sentence, 2)


async def test_a_connection_removed_before_the_job_runs_stops_it_with_a_sentence(
    writer: Browser, check_runtime: Runtime
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    asked = fix(article)
    assert writer.delete("/settings/model-connection").status_code == 204

    await editing_worker(check_runtime).run_until_idle()

    with check_runtime.read_transaction() as session:
        job = session.get_one(Job, asked.json()["job_id"])
    assert (job.status, job.error_message) == (
        JobStatus.FAILED,
        "The edits stopped: Add a model connection in Settings first.",
    )


async def test_a_saved_key_that_can_no_longer_be_read_stops_the_run_with_a_sentence(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient, tmp_path: Path
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    lose_the_keys(check_runtime, tmp_path)

    job = await edit(check_runtime, article)

    assert (job.status, job.error_message) == (
        JobStatus.FAILED,
        f"The edits stopped: {KEY_UNREADABLE}",
    )
    assert model.received_requests == ()


async def test_an_endpoint_the_installation_does_not_allow_stops_the_run_with_a_sentence(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved(writer, api_type="ollama", base_url="http://127.0.0.1:11434", api_key=None)
    article = Article(writer, check_runtime, marked(FIRST))
    await add_source(article)
    put(article)
    monkeypatch.setenv(MODEL_ENDPOINTS_ENV, "public")

    job = await edit(check_runtime, article)

    assert job.status is JobStatus.FAILED
    assert (job.error_message or "").startswith("The edits stopped: ")
    assert "public internet" in (job.error_message or "")
    assert comment_status(article)["status"] == "pending"


async def test_a_prompt_that_did_not_fit_the_models_window_stops_the_run_with_a_sentence(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    serve(monkeypatch, _Overfull())

    job = await edit(check_runtime, article)

    assert (job.status, job.error_message) == (
        JobStatus.FAILED,
        "The edits stopped: The prompt did not fit the model's context window.",
    )


class _Overfull(FakeLLMClient):
    """A model whose context window the prompt overflowed, as on a local server with a small one."""

    async def complete(self, request: LLMRequest) -> LLMResponse:
        raise LLMContextOverflow()


async def test_a_run_for_an_article_that_is_gone_or_has_no_owner_is_dropped(
    check_runtime: Runtime,
) -> None:
    with check_runtime.transaction() as session:
        job = JobQueue(session).enqueue(kind=PROPOSE_EDITS, payload={"comment_ids": [FIRST]})

    await editing_worker(check_runtime).run_until_idle()

    with check_runtime.read_transaction() as session:
        done = session.get_one(Job, job.id)
    assert (done.status, done.result) == (JobStatus.SUCCEEDED, {"discarded": True})


# ---------------------------------------------------------------- stopping


async def test_a_run_cancelled_between_groups_keeps_the_first_and_asks_for_no_more(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    article = await _started(writer, check_runtime, two_groups(), FIRST, SECOND, THIRD)

    def the_writer_stops_the_run(request: LLMRequest) -> None:
        with check_runtime.transaction() as session:
            JobQueue(session).cancel(
                session.get_one(Job, edit_jobs(check_runtime, article.id)[0].id)
            )

    client = HookedClient(the_writer_stops_the_run)
    serve(monkeypatch, client)
    script(client, answer(SHORTER))

    job = await edit(check_runtime, article)

    assert job.status is JobStatus.CANCELLED
    assert len(client.received_requests) == 1
    assert [item["comment_ids"] for item in _proposals(article)] == [[FIRST, SECOND]]
    assert comment_status(article, THIRD)["status"] == "pending"
    last = listing(article)["run"]["last"]
    assert (last["status"], last["proposed"]) == ("cancelled", 2)


# ---------------------------------------------------------------- provenance


async def test_the_model_calls_are_recorded_under_an_operation_that_ends_with_the_job(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, two_groups(), FIRST, SECOND, THIRD)
    script(model, answer(SHORTER), answer("Shorter."))

    await edit(check_runtime, article)

    me = writer.user()
    assert me is not None
    with check_runtime.read_transaction() as session:
        (operation,) = session.scalars(select(Operation)).all()
        calls = session.scalars(select(ModelInvocation)).all()
    assert (operation.kind, operation.user_id, operation.project_id, operation.article_id) == (
        PROPOSE_EDITS,
        me["id"],
        article.project_id,
        article.id,
    )
    assert (operation.status, operation.error) == (OperationStatus.SUCCEEDED, None)
    assert operation.completed_at is not None
    assert (
        sorted((call.template_id, call.operation_id, call.outcome.value) for call in calls)
        == [(PROPOSE, operation.id, "accepted")] * 2
    )


async def test_the_operation_of_a_run_that_stopped_is_failed_and_keeps_its_calls(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    model.script_failure(PROPOSE, InjectableFailure.AUTHENTICATION)

    await edit(check_runtime, article)

    with check_runtime.read_transaction() as session:
        (operation,) = session.scalars(select(Operation)).all()
        outcomes = [call.outcome.value for call in session.scalars(select(ModelInvocation))]
    assert operation.status is OperationStatus.FAILED
    assert operation.error == "The edits stopped: injected LLM failure: authentication."
    assert outcomes == ["provider_error"]


@pytest.mark.parametrize(
    "fault",
    [
        RuntimeError("the database fell over with a private detail"),
        OperationalError("INSERT INTO t VALUES (?)", ("a private detail",), Exception("busy")),
    ],
    ids=["a bug", "a database error"],
)
async def test_a_run_that_breaks_for_another_reason_tells_the_writer_to_try_again(
    writer: Browser,
    check_runtime: Runtime,
    model: FakeLLMClient,
    captured: Captured,
    monkeypatch: pytest.MonkeyPatch,
    fault: Exception,
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)

    def fall_over(*_args: object, **_kwargs: object) -> None:
        raise fault

    monkeypatch.setattr("groundscribe.editing.job.verify", fall_over)
    script(model, answer(SHORTER))

    job = await edit(check_runtime, article)

    assert (job.status, job.error_message) == (JobStatus.FAILED, UNEXPECTED)
    assert listing(article)["run"]["last"]["error"] == UNEXPECTED
    with check_runtime.read_transaction() as session:
        (operation,) = session.scalars(select(Operation)).all()
    assert (operation.status, operation.error) == (OperationStatus.FAILED, type(fault).__name__)
    assert [
        line["error_type"]
        for line in captured.lines()
        if line["event"] == "edits.failed_unexpectedly"
    ] == [type(fault).__name__]
    assert "private detail" not in json.dumps(dict(events_of(check_runtime, job.id)), default=str)


async def test_a_run_that_was_failed_by_anything_but_itself_shows_the_writer_the_same_sentence(
    writer: Browser, check_runtime: Runtime
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    fix(article)

    async def lost(context: JobContext) -> JobOutcome:
        raise RuntimeError("worker serve stopped reporting; lease expired")

    await Worker(
        transaction=check_runtime.transaction, handlers={PROPOSE_EDITS: lost}
    ).run_until_idle()

    assert listing(article)["run"]["last"]["error"] == UNEXPECTED


class _Cancelled(FakeLLMClient):
    """A model whose call is interrupted: the worker is told to stop while it is waited on."""

    async def complete(self, request: LLMRequest) -> LLMResponse:
        task = asyncio.current_task()
        assert task is not None
        task.cancel()
        await asyncio.sleep(0)
        raise AssertionError("the call was not interrupted")


async def test_a_run_that_is_interrupted_closes_its_operation_and_is_handed_back(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    serve(monkeypatch, _Cancelled())
    asked = fix(article)

    with pytest.raises(asyncio.CancelledError):
        await editing_worker(check_runtime).run_until_idle()

    with check_runtime.read_transaction() as session:
        (operation,) = session.scalars(select(Operation)).all()
        job = session.get_one(Job, asked.json()["job_id"])
    assert (operation.status, operation.error) == (OperationStatus.FAILED, "Cancelled")
    assert job.status is JobStatus.PENDING


# ---------------------------------------------------------------- what it never holds


async def test_the_endpoint_is_resolved_and_the_client_built_after_the_snapshot_transaction_ended(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    script(model, answer(SHORTER))
    asked = fix(article)
    seen: list[str] = []
    real = Runtime.read_transaction

    @contextmanager
    def reading(self: Runtime) -> Iterator[Session]:
        seen.append("read transaction opened")
        with real(self) as session:
            yield session
        seen.append("read transaction closed")

    def build(api_type: object, **settings: object) -> FakeLLMClient:
        seen.append("client built")
        return model

    monkeypatch.setattr(Runtime, "read_transaction", reading)
    monkeypatch.setattr("groundscribe.connections.targets.build_client", build)

    await editing_worker(check_runtime).run_until_idle()

    assert seen[:3] == ["read transaction opened", "read transaction closed", "client built"]
    with check_runtime.read_transaction() as session:
        assert session.get_one(Job, asked.json()["job_id"]).status is JobStatus.SUCCEEDED


async def test_no_transaction_is_held_while_the_model_is_called(
    writer: Browser,
    check_runtime: Runtime,
    file_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A second connection takes the write lock during each call and commits.

    Were the job holding a transaction across a call, that write would wait out
    the busy timeout and fail.
    """
    monkeypatch.setattr("groundscribe.db.BUSY_TIMEOUT_MS", 500)
    other_process = create_engine(file_engine.url.render_as_string(hide_password=False))
    written: list[str] = []

    def write_while_the_model_thinks(request: LLMRequest) -> None:
        with transactions(other_process)() as session:
            written.append(JobQueue(session).enqueue(kind=f"during-{request.call_key}").id)

    article = await _started(writer, check_runtime, marked(FIRST), FIRST)
    client = HookedClient(write_while_the_model_thinks)
    serve(monkeypatch, client)
    script(client, answer(SHORTER))

    job = await asyncio.wait_for(edit(check_runtime, article), timeout=20)
    other_process.dispose()

    assert (job.status, comment_status(article)["status"]) == (JobStatus.SUCCEEDED, "proposed")
    assert len(written) == 1


KEY = "sk-audit-Zq7+Kx/9f3a7c1e5b2d4086"


async def test_the_key_is_in_no_job_event_record_or_log_even_when_the_endpoint_quotes_it(
    writer: Browser,
    check_runtime: Runtime,
    captured: Captured,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    saved(writer, api_key=KEY)
    article = Article(writer, check_runtime, marked(FIRST))
    await add_source(article)
    put(article)
    endpoint = Clients(refusing(401, f"Refused {KEY}"))
    monkeypatch.setattr("groundscribe.connections.targets.build_client", endpoint)

    job = await edit(check_runtime, article)

    assert job.status is JobStatus.FAILED
    assert {request.headers["authorization"] for request in endpoint.requests} == {f"Bearer {KEY}"}
    with check_runtime.read_transaction() as session:
        tables = [
            row
            for name in (
                "jobs",
                "job_events",
                "operations",
                "model_invocations",
                "comments",
                "edit_proposals",
            )
            for row in session.execute(text(f"SELECT * FROM {name}"))
        ]
    everything = json.dumps([tuple(row) for row in tables], default=str)
    assert KEY not in everything
    assert quote(KEY, safe="") not in everything
    assert KEY not in captured.received() + " ".join(str(line) for line in captured.lines())
    assert KEY not in "".join(response.text for response in writer.history)
    for path in (tmp_path / "blobs").rglob("*"):
        if path.is_file():
            assert KEY.encode() not in path.read_bytes()
