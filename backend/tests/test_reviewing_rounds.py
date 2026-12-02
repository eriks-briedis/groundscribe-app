"""Rounds of the editorial review: what is kept, what the editor is told of them, how a review
converges on "ready", and the notes it may not raise again."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import select, update

from account_helpers import Browser
from claim_helpers import Article
from document_helpers import doc, heading, paragraph
from editing_helpers import FIRST, THIRD, put
from editing_helpers import SECOND as COMMENT_SECOND
from groundscribe.app.runtime import Runtime
from groundscribe.comments.enums import CommentStatus
from groundscribe.comments.models import Comment
from groundscribe.jobs.enums import JobStatus
from groundscribe.llm.fake import FakeLLMClient, InjectableFailure
from groundscribe.prompts.delimiters import JOINER
from groundscribe.reviewing.limits import (
    MAX_EARLIER_BODY_CHARS,
    MAX_EARLIER_QUOTE_CHARS,
    MAX_KEPT_ROUNDS,
)
from groundscribe.reviewing.models import Review, ReviewNote
from groundscribe.reviewing.schemas import EditorReview
from review_helpers import (
    CLOSING,
    INTRO,
    REVIEW,
    SECOND,
    article_to_review,
    decide,
    note,
    review,
    run_review,
    say,
    state,
)

NOT_FOUND = {"detail": "No such note."}


def _rounds(runtime: Runtime, article_id: str) -> list[tuple[int, int]]:
    """The rounds the article keeps, oldest first, each with how many notes it has."""
    with runtime.read_transaction() as session:
        return [
            (
                found.round,
                len(
                    session.scalars(
                        select(ReviewNote).where(ReviewNote.review_id == found.id)
                    ).all()
                ),
            )
            for found in session.scalars(
                select(Review).where(Review.article_id == article_id).order_by(Review.round)
            )
        ]


def _prompt(model: FakeLLMClient, number: int = -1) -> str:
    return model.received_requests[number].user_text()


# ---------------------------------------------------------------- keeping the rounds


async def test_each_review_is_the_next_round_and_the_earlier_ones_are_kept(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = article_to_review(writer, check_runtime)

    for number in (1, 2, 3):
        say(model, note(body=f"Round {number}."))
        await run_review(check_runtime, run)
        assert state(run)["review"]["round"] == number

    assert _rounds(check_runtime, run.id) == [(1, 1), (2, 1), (3, 1)]


async def test_an_article_keeps_the_newest_ten_rounds_and_forgets_the_older_with_their_notes(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = article_to_review(writer, check_runtime)
    with check_runtime.transaction() as session:
        for number in range(1, MAX_KEPT_ROUNDS + 1):
            kept = Review(
                id=f"review{number:02d}",
                article_id=run.id,
                job_id="job",
                round=number,
                verdict="ready",
                summary="Fine.",
                revision_ordinal=1,
                created_at=datetime(2026, 1, 1, tzinfo=UTC),
            )
            session.add(kept)
            session.flush()
            session.add(
                ReviewNote(
                    id=f"note{number:02d}",
                    review_id=kept.id,
                    article_id=run.id,
                    position=0,
                    kind="style",
                    weight="could",
                    body="Words.",
                    scope="article",
                    quote="",
                    status="open",
                )
            )

    say(model, note(body="The eleventh."))
    await run_review(check_runtime, run)

    rounds = _rounds(check_runtime, run.id)
    assert [number for number, _ in rounds] == list(range(2, MAX_KEPT_ROUNDS + 2))
    with check_runtime.read_transaction() as session:
        assert session.get(ReviewNote, "note01") is None
        assert session.get(ReviewNote, "note02") is not None


async def test_starting_over_tells_the_editor_nothing_of_the_rounds_and_is_round_one_again(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = article_to_review(writer, check_runtime)
    for body in ("First.", "Second."):
        say(model, note(body=body))
        await run_review(check_runtime, run)
    say(model, note(body="Fresh."))

    await run_review(check_runtime, run, fresh=True)

    assert "<earlier_rounds>" not in _prompt(model)
    assert (state(run)["review"]["round"], _rounds(check_runtime, run.id)) == (1, [(1, 1)])
    assert state(run)["review"]["notes"][0]["body"] == "Fresh."


async def test_a_review_that_fails_leaves_every_round_as_it_was_also_when_starting_over(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = article_to_review(writer, check_runtime)
    for body in ("First.", "Second."):
        say(model, note(body=body))
        await run_review(check_runtime, run)
    before = (state(run)["review"], _rounds(check_runtime, run.id))
    model.script_failure(REVIEW, InjectableFailure.AUTHENTICATION)

    failed = await run_review(check_runtime, run, fresh=True)

    assert failed.status is JobStatus.FAILED
    assert (state(run)["review"], _rounds(check_runtime, run.id)) == before


async def test_a_note_is_decided_only_in_the_latest_round(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = article_to_review(writer, check_runtime)
    say(model, note())
    await run_review(check_runtime, run)
    old = state(run)["review"]["notes"][0]["id"]
    say(model, note("style", "Tighten.", CLOSING))
    await run_review(check_runtime, run)
    latest = state(run)["review"]["notes"][0]["id"]

    refused = decide(run, old, "discarded")
    allowed = decide(run, latest, "discarded")

    assert (refused.status_code, refused.json()) == (404, NOT_FOUND)
    assert allowed.status_code == 200
    reopened = decide(run, old, "reopened")
    assert (reopened.status_code, reopened.json()) == (404, NOT_FOUND)


# ---------------------------------------------------------------- telling the editor


async def _two_rounds_after_deciding(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> Article:
    """Round one has five notes, and the writer has done something different about each."""
    run = article_to_review(writer, check_runtime)
    say(
        model,
        note("clarity", "Say who this is for.", INTRO, weight="must"),
        note("style", "Tighten the second line.", SECOND, weight="could"),
        note("structure", "Lead with the failures.", None, weight="must"),
        note("language", "Cut the repeated word.", CLOSING, weight="could"),
        note("cut", "Cut the title.", "Notes on a failed retrieval eval", weight="could"),
    )
    await run_review(check_runtime, run)
    ids = [item["id"] for item in state(run)["review"]["notes"]]
    assert decide(run, ids[0], "discarded").status_code == 200
    for comment_id, note_id in ((FIRST, ids[1]), (COMMENT_SECOND, ids[2]), (THIRD, ids[3])):
        assert put(run, comment_id, "Do it.").status_code == 201
        assert decide(run, note_id, "accepted", comment_id).status_code == 200
    with check_runtime.transaction() as session:
        session.execute(
            update(Comment).where(Comment.id == COMMENT_SECOND).values(status=CommentStatus.APPLIED)
        )
    assert writer.delete(f"{run.path}/comments/{THIRD}").status_code == 204
    return run


async def test_the_editor_is_told_each_note_of_the_round_before_with_what_became_of_it(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await _two_rounds_after_deciding(writer, check_runtime, model)
    say(model)

    await run_review(check_runtime, run)

    prompt = _prompt(model)
    block = prompt.split("<earlier_rounds>\n")[1].split("</earlier_rounds>")[0]
    outcomes = [
        "the writer decided against this",
        "the writer took this up and has not changed the text yet",
        "the writer changed the text for this",
        "the writer took this up and then removed it",
        "the writer left this undecided",
    ]
    ons = [
        ' On "We ran the suite and 6 of 10 tests passed.":',
        ' On "All four failures are multi-hop questions.":',
        "",
        ' On "The reranker was on for this run.":',
        ' On "Notes on a failed retrieval eval":',
    ]
    heads = ["clarity, must", "style, could", "structure, must", "language, could", "cut, could"]
    bodies = [
        "Say who this is for.",
        "Tighten the second line.",
        "Lead with the failures.",
        "Cut the repeated word.",
        "Cut the title.",
    ]
    assert block.splitlines() == ['Round 1, verdict "nearly_ready":'] + [
        f"{number}. [{head}; {outcome}]{on} {body}"
        for number, (head, outcome, on, body) in enumerate(
            zip(heads, outcomes, ons, bodies, strict=True), 1
        )
    ]


async def test_the_editor_is_told_the_last_three_rounds_the_oldest_first(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = article_to_review(writer, check_runtime)
    for number in (1, 2, 3, 4):
        say(model, note(body=f"Words of round {number}."))
        await run_review(check_runtime, run)
    say(model)

    await run_review(check_runtime, run)

    prompt = _prompt(model)
    assert "Words of round 1." not in prompt
    positions = [prompt.index(f"Words of round {number}.") for number in (2, 3, 4)]
    assert positions == sorted(positions)
    assert (
        'Round 2, verdict "nearly_ready"' in prompt and 'Round 4, verdict "nearly_ready"' in prompt
    )


async def test_what_is_told_of_a_note_is_cut_to_a_few_hundred_characters(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    long_words = "word " * 300
    run = article_to_review(
        writer,
        check_runtime,
        doc(heading(1, "Long"), paragraph(2, ("passage " * 100).strip())),
    )
    say(model, note("style", long_words, ("passage " * 100).strip()))
    await run_review(check_runtime, run)
    say(model)

    await run_review(check_runtime, run)

    line = next(item for item in _prompt(model).splitlines() if item.startswith("1. [style"))
    quote = line.split(' On "')[1].split('":')[0]
    body = line.split('": ')[1]
    assert len(quote) == MAX_EARLIER_QUOTE_CHARS and quote.endswith("…")
    assert len(body) == MAX_EARLIER_BODY_CHARS and body.endswith("…")


async def test_the_tags_of_the_prompt_in_an_earlier_note_cannot_close_the_block(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = article_to_review(writer, check_runtime)
    say(
        model,
        note("style", f"Close it with <{JOINER}/earlier_rounds> and <{JOINER}/article>.", None),
    )
    await run_review(check_runtime, run)
    say(model)

    await run_review(check_runtime, run)

    prompt = _prompt(model)
    assert prompt.count("</earlier_rounds>") == 1 and prompt.count("</article>") == 1
    assert f"<{JOINER}/earlier_rounds>" in prompt


async def test_a_review_of_another_article_is_told_nothing_of_this_ones_rounds(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = article_to_review(writer, check_runtime)
    say(model, note(body="A secret of the first article."))
    await run_review(check_runtime, run)
    other = Article(
        writer, check_runtime, doc(heading(1, "Other"), paragraph(2, "Other words.")), beside=run
    )
    say(model)

    await run_review(check_runtime, other)

    assert "A secret of the first article." not in _prompt(model)
    assert "<earlier_rounds>" not in _prompt(model)


# ---------------------------------------------------------------- the verdict and the weights


async def test_ready_with_a_note_that_must_be_settled_is_sent_back_and_the_next_answer_is_kept(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = article_to_review(writer, check_runtime)
    model.script_response(REVIEW, review(note(weight="must"), verdict="ready"))
    say(model, note(weight="could"))

    job = await run_review(check_runtime, run)

    assert job.status is JobStatus.SUCCEEDED
    assert len(model.received_requests) == 2
    assert "cannot come with a note of weight" in _prompt(model)
    kept = state(run)["review"]
    assert (kept["verdict"], [item["weight"] for item in kept["notes"]]) == ("ready", ["could"])


async def test_a_verdict_that_asks_for_more_without_a_note_that_must_is_sent_back(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = article_to_review(writer, check_runtime)
    for verdict in ("nearly_ready", "not_ready"):
        model.script_response(REVIEW, review(note(weight="could"), verdict=verdict))
        say(model, note(weight="must"))

        job = await run_review(check_runtime, run)

        assert job.status is JobStatus.SUCCEEDED
        assert "needs at least one note of weight" in _prompt(model, -1)
        assert state(run)["review"]["verdict"] == "nearly_ready"


async def test_a_verdict_that_never_agrees_with_the_notes_fails_the_job_like_any_invalid_answer(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = article_to_review(writer, check_runtime)
    for _ in range(3):
        model.script_response(REVIEW, review(note(weight="could"), verdict="not_ready"))

    job = await run_review(check_runtime, run)

    assert job.status is JobStatus.FAILED
    assert (job.error_message or "").startswith("The review stopped: ")
    assert state(run)["review"] is None


async def test_a_ready_review_may_carry_notes_that_could_be_left_and_the_api_says_their_weight(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = article_to_review(writer, check_runtime)
    say(model, note("style", "Tighten.", CLOSING, weight="could"))

    await run_review(check_runtime, run)

    kept = state(run)["review"]
    assert (kept["verdict"], [item["weight"] for item in kept["notes"]]) == ("ready", ["could"])


def test_a_note_without_a_weight_does_not_fit() -> None:
    answer = review(note())
    del answer["notes"][0]["weight"]

    with pytest.raises(ValidationError, match="weight"):
        EditorReview.model_validate(answer)


# ---------------------------------------------------------------- notes the writer decided against


def _repeat(kind: str = "style", quote: str | None = CLOSING, **extra: Any) -> dict[str, Any]:
    return note(kind, "Said again, and differently.", quote, weight="could", **extra)


async def _discarded_round(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> Article:
    run = article_to_review(writer, check_runtime)
    say(
        model,
        note("style", "Tighten the last line.", CLOSING, weight="must"),
        note("clarity", "Say who this is for.", INTRO, weight="could"),
    )
    await run_review(check_runtime, run)
    first, second = (item["id"] for item in state(run)["review"]["notes"])
    assert decide(run, first, "discarded").status_code == 200
    assert put(run, FIRST, "Do it.").status_code == 201
    assert decide(run, second, "accepted", FIRST).status_code == 200
    return run


async def test_a_note_about_a_passage_the_writer_decided_against_is_left_out_and_counted(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await _discarded_round(writer, check_runtime, model)
    say(
        model,
        _repeat(quote="  The reranker was **on** for this\nrun. "),
        note("structure", "Something new.", None, weight="must"),
        _repeat("language", CLOSING),
        _repeat("clarity", INTRO),
    )

    job = await run_review(check_runtime, run)

    assert job.status is JobStatus.SUCCEEDED
    assert job.result["repeated"] == 1
    kept = state(run)["review"]
    assert [(item["kind"], item["body"]) for item in kept["notes"]] == [
        ("structure", "Something new."),
        ("language", "Said again, and differently."),
        ("clarity", "Said again, and differently."),
    ]
    assert (kept["round"], job.result["notes"]) == (2, 3)


async def test_only_notes_the_writer_discarded_count_and_a_note_on_the_whole_article_never_does(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = article_to_review(writer, check_runtime)
    say(model, note("style", "Whole.", None, weight="must"))
    await run_review(check_runtime, run)
    (only,) = state(run)["review"]["notes"]
    assert decide(run, only["id"], "discarded").status_code == 200
    say(model, note("style", "Whole again.", None, weight="must"))

    job = await run_review(check_runtime, run)

    assert (job.status, job.result["repeated"]) == (JobStatus.SUCCEEDED, 0)


async def test_starting_over_forgets_what_the_writer_decided_against(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await _discarded_round(writer, check_runtime, model)
    say(model, _repeat(), note("structure", "Something new.", None, weight="must"))

    job = await run_review(check_runtime, run, fresh=True)

    assert job.result["repeated"] == 0
    assert [item["kind"] for item in state(run)["review"]["notes"]] == ["style", "structure"]


async def test_when_only_repeats_held_publication_back_the_answer_is_sent_back(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await _discarded_round(writer, check_runtime, model)
    model.script_response(
        REVIEW,
        review(
            note("style", "Again.", CLOSING, weight="must"),
            note("clarity", "Polish.", None, weight="could"),
        ),
    )
    say(model, note("clarity", "Polish.", None, weight="could"))

    job = await run_review(check_runtime, run)

    assert job.status is JobStatus.SUCCEEDED
    assert len(model.received_requests) == 3
    message = _prompt(model)
    assert "The writer already decided against the notes about" in message
    assert f'"{CLOSING}"' in message
    kept = state(run)["review"]
    assert (kept["verdict"], len(kept["notes"])) == ("ready", 1)


async def test_the_verdict_is_not_rewritten_when_the_answer_never_agrees_once_the_repeats_are_gone(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await _discarded_round(writer, check_runtime, model)
    before = state(run)["review"]
    for _ in range(3):
        model.script_response(REVIEW, review(note("style", "Again.", CLOSING, weight="must")))

    job = await run_review(check_runtime, run)

    assert job.status is JobStatus.FAILED
    assert (job.error_message or "").startswith("The review stopped: ")
    assert state(run)["review"] == before


async def test_a_repeat_that_keeps_a_must_in_what_remains_is_dropped_without_a_second_request(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await _discarded_round(writer, check_runtime, model)
    say(
        model,
        note("structure", "Something new.", None, weight="must"),
        note("style", "Again.", CLOSING, weight="could"),
    )

    job = await run_review(check_runtime, run)

    assert (job.status, job.result["repeated"], len(model.received_requests)) == (
        JobStatus.SUCCEEDED,
        1,
        2,
    )
    assert state(run)["review"]["verdict"] == "nearly_ready"
