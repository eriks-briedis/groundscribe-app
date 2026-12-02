"""Claims follow the document: a save marks, keeps, invalidates and detaches them."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import event, func, select

from account_helpers import Browser, SteppedClock
from claim_helpers import CLAIM, PASSED, Article, article, events_of
from document_helpers import claim, claimed, doc, heading, paragraph, text
from groundscribe.app.runtime import Runtime
from groundscribe.claims.enums import CheckOutcome, ClaimKind, ClaimOrigin
from groundscribe.claims.ledger import ClaimLedger
from groundscribe.claims.models import Claim, ClaimEvent, PendingAnchor
from groundscribe.claims.sync import EDITED_REASON
from groundscribe.projects.models import Article as ArticleRow
from project_helpers import (
    article_path,
    create_article,
    open_document,
    revisions,
    save,
    saved,
)
from source_helpers import read_sources, replace, uploaded

NINE = "9 of 10 tests passed"
CHECKED = "The linked passage gives the same count."


def _new(writer: Browser, runtime: Runtime, sentence: str = PASSED) -> Article:
    return Article(writer, runtime, article(sentence))


def _linked(writer: Browser, runtime: Runtime, sentence: str = PASSED) -> Article:
    """An article whose claim a check found evidence-linked, standing in for the checking step."""
    started = _new(writer, runtime, sentence)
    started.check(CheckOutcome.EVIDENCE_LINKED, reason=CHECKED)
    return started


# ---------------------------------------------------------------- marking


def test_a_new_project_with_a_marked_sentence_starts_with_an_unchecked_claim(
    writer: Browser, runtime: Runtime
) -> None:
    started = _new(writer, runtime)

    found = started.claim()

    assert found["id"] == CLAIM
    assert (found["text"], found["state"], found["kind"], found["origin"]) == (
        PASSED,
        "unchecked",
        "unknown",
        "author",
    )
    assert (found["attached"], found["reason"], found["pending_anchor"]) == (True, None, None)
    assert found["evidence"] == []
    assert started.history() == [("created", "Marked as a claim.")]
    assert events_of(runtime)[0].revision_ordinal == 1


def test_saving_a_document_that_marks_a_sentence_creates_an_unchecked_claim(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime)

    started.save(article())

    assert started.state() == "unchecked"
    assert started.history() == [("created", "Marked as a claim.")]
    assert events_of(runtime)[0].revision_ordinal == 2
    assert started.claims()["counts"]["unchecked"] == 1


def test_a_claim_is_made_from_the_whole_marked_text_even_across_blocks(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime)

    started.save(
        doc(
            heading(1, "Notes"),
            paragraph(2, text("6 of 10 tests", claim(CLAIM))),
            paragraph(3, text("passed", claim(CLAIM))),
        )
    )

    assert started.claim()["text"] == "6 of 10 testspassed"
    assert len(started.claims()["claims"]) == 1


def test_two_marks_with_one_id_are_one_claim_and_the_save_still_succeeds(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime)

    started.save(
        doc(
            claimed(1, CLAIM, "6 of 10 tests passed"),
            paragraph(2, "Between."),
            claimed(3, CLAIM, "6 of 10 tests passed"),
        )
    )

    assert [found["id"] for found in started.claims()["claims"]] == [CLAIM]
    assert started.history() == [("created", "Marked as a claim.")]


@pytest.mark.parametrize("claim_id", ["c-17", "CLAIM00001", "claim00001x", "claim0001"])
def test_a_mark_whose_id_is_not_of_the_shape_the_editor_hands_out_is_inert(
    writer: Browser, runtime: Runtime, claim_id: str
) -> None:
    started = Article(writer, runtime)

    started.save(article(claim_id=claim_id))

    assert started.claims() == {
        "counts": dict.fromkeys(
            (
                "unchecked",
                "evidence_linked",
                "needs_rechecking",
                "unsupported",
                "contradicted",
                "resolved",
            ),
            0,
        ),
        "claims": [],
        "pending": [],
        "check": {"running_job_id": None, "last": None},
    }


# ---------------------------------------------------------------- what leaves a judgement alone


def _moved_to_another_block() -> dict[str, Any]:
    return doc(
        heading(1, "Notes on a failed retrieval eval"),
        paragraph(5, "A new opening paragraph."),
        claimed(6, CLAIM, PASSED, before="We reran the suite: "),
    )


def _split_by_bold() -> dict[str, Any]:
    bold = {"type": "bold"}
    return doc(
        heading(1, "Notes on a failed retrieval eval"),
        paragraph(
            2,
            "We reran the suite: ",
            text("6 of ", bold, claim(CLAIM)),
            text("10 tests passed", claim(CLAIM)),
            ".",
        ),
    )


def _spaced_out() -> dict[str, Any]:
    return article("6 of  10 tests   passed")


@pytest.mark.parametrize(
    "document", [_moved_to_another_block, _split_by_bold, _spaced_out, article]
)
def test_moving_reformatting_or_resaving_unchanged_words_changes_nothing(
    writer: Browser, runtime: Runtime, document: Callable[[], dict[str, Any]]
) -> None:
    started = _linked(writer, runtime)
    before = (started.claim(), events_of(runtime))

    started.save(document(), checkpoint=True)

    found = started.claim()
    assert found == before[0] | {"text": found["text"]}
    assert [(e.sequence, e.kind, e.summary) for e in events_of(runtime)] == [
        (e.sequence, e.kind, e.summary) for e in before[1]
    ]
    assert (found["state"], found["reason"]) == ("evidence_linked", CHECKED)


def test_saving_the_identical_document_again_writes_nothing(
    writer: Browser, runtime: Runtime
) -> None:
    started = _linked(writer, runtime)
    started.save(_moved_to_another_block())
    events = len(events_of(runtime))

    started.save(_moved_to_another_block(), checkpoint=True)

    assert len(events_of(runtime)) == events


# ---------------------------------------------------------------- changing the words


@pytest.mark.parametrize(
    "outcome",
    [CheckOutcome.EVIDENCE_LINKED, CheckOutcome.CONTRADICTED, CheckOutcome.UNSUPPORTED],
)
def test_changing_the_words_of_a_judged_claim_asks_for_a_recheck_and_says_so(
    writer: Browser, runtime: Runtime, outcome: CheckOutcome
) -> None:
    started = _new(writer, runtime)
    started.check(outcome)

    started.save(article(NINE))

    found = started.claim()
    assert (found["state"], found["reason"], found["text"]) == (
        "needs_rechecking",
        EDITED_REASON,
        NINE,
    )
    assert started.history()[-1] == (
        "edited",
        "You changed the sentence. The earlier judgement no longer applied.",
    )
    assert events_of(runtime)[-1].actor.value == "author"


@pytest.mark.parametrize("outcome", [CheckOutcome.UNCHECKED, None])
def test_changing_the_words_of_a_claim_without_a_judgement_only_notes_it(
    writer: Browser, runtime: Runtime, outcome: CheckOutcome | None
) -> None:
    started = _new(writer, runtime)
    if outcome is not None:
        started.check(outcome)

    started.save(article(NINE))

    found = started.claim()
    assert (found["state"], found["text"]) == ("unchecked", NINE)
    assert started.history()[-1] == ("edited", "You changed the sentence.")


def test_a_claim_waiting_for_a_recheck_stays_so_when_its_words_change_again(
    writer: Browser, runtime: Runtime
) -> None:
    started = _linked(writer, runtime)
    started.save(article(NINE))

    started.save(article("8 of 10 tests passed"))

    assert started.state() == "needs_rechecking"
    assert started.history()[-1] == ("edited", "You changed the sentence.")


def test_changing_the_words_of_a_resolved_claim_opens_the_finding_again(
    writer: Browser, runtime: Runtime
) -> None:
    started = _new(writer, runtime)
    started.check(CheckOutcome.CONTRADICTED)
    assert started.resolve(reason="source_wrong").status_code == 200

    started.save(article(NINE))

    found = started.claim()
    assert (found["state"], found["reason"], found["resolution"]) == (
        "needs_rechecking",
        EDITED_REASON,
        None,
    )
    assert started.history()[-2:] == [
        ("edited", "You changed the sentence. The earlier judgement no longer applied."),
        ("reopened", "You changed the sentence, so the finding is open again."),
    ]
    with runtime.read_transaction() as session:
        row = session.get_one(Claim, CLAIM)
        assert (
            row.resolved_reason,
            row.resolved_note,
            row.resolved_at,
            row.resolved_text_hash,
        ) == (
            None,
            None,
            None,
            None,
        )


# ---------------------------------------------------------------- the acceptance case


def test_a_changed_number_asks_for_a_recheck_keeps_the_link_and_changing_it_back_restores_the_check(
    writer: Browser, runtime: Runtime
) -> None:
    """The source says 6 of 10; the writer says 9; the link stays and the old judgement goes."""
    started = _new(writer, runtime)
    notes = uploaded(
        writer,
        started.project_id,
        "eval-run-notes.md",
        b"Suite: retrieval-v2. 6 of 10 tests passed.",
    )
    read_sources(runtime)
    source = writer.get(f"/projects/{started.project_id}/sources").json()[0]
    assert (
        started.attach(source_id=source["id"], revision_ordinal=1, segment_ordinal=0).status_code
        == 201
    )
    started.check(CheckOutcome.EVIDENCE_LINKED, reason=CHECKED)
    assert started.state() == "evidence_linked"
    assert notes["id"] == source["id"]

    started.save(article(NINE), checkpoint=True)

    found = started.claim()
    assert (found["state"], found["reason"]) == ("needs_rechecking", EDITED_REASON)
    assert [(link["source"]["name"], link["stale"]) for link in found["evidence"]] == [
        ("eval-run-notes.md", False)
    ]

    started.save(article(PASSED), checkpoint=True)

    found = started.claim()
    assert (found["state"], found["reason"], found["text"]) == ("evidence_linked", CHECKED, PASSED)
    assert len(found["evidence"]) == 1
    assert started.history()[-2:] == [
        ("edited", "You changed the sentence. The earlier judgement no longer applied."),
        ("edited", "The sentence is as it was when it was last checked."),
    ]


def test_changing_the_words_back_restores_a_finding_as_well(
    writer: Browser, runtime: Runtime
) -> None:
    started = _new(writer, runtime)
    started.check(CheckOutcome.UNSUPPORTED, reason="No passage gives this count.")
    started.save(article(NINE))

    started.save(article("6 of  10 tests passed"))

    found = started.claim()
    assert (found["state"], found["reason"]) == ("unsupported", "No passage gives this count.")


def test_changing_the_words_back_does_not_restore_a_check_whose_passage_has_gone(
    writer: Browser, runtime: Runtime
) -> None:
    started = _new(writer, runtime)
    source = _read_source(writer, runtime, started)
    assert started.attach(**_segment(source)).status_code == 201
    started.check(CheckOutcome.EVIDENCE_LINKED, reason=CHECKED)
    started.save(article(NINE))
    assert (
        replace(
            writer, started.project_id, source["id"], "eval-run-notes.md", b"Suite: v3."
        ).status_code
        == 201
    )
    read_sources(runtime)
    assert started.claim()["evidence"][0]["stale"] is True

    started.save(article(PASSED))

    found = started.claim()
    assert (found["state"], found["reason"]) == ("needs_rechecking", EDITED_REASON)


def test_changing_the_words_back_does_not_restore_a_check_for_a_claim_waiting_on_new_evidence(
    writer: Browser, runtime: Runtime
) -> None:
    started = _linked(writer, runtime)
    source = _read_source(writer, runtime, started)
    assert started.attach(**_segment(source)).status_code == 201
    started.save(article(NINE))

    started.save(article(PASSED))

    found = started.claim()
    assert found["state"] == "needs_rechecking"
    assert (
        found["reason"]
        == "Evidence was attached. It has not been checked against the sentence yet."
    )


def _read_source(writer: Browser, runtime: Runtime, started: Article) -> dict[str, Any]:
    uploaded(
        writer,
        started.project_id,
        "eval-run-notes.md",
        b"Suite: retrieval-v2. 6 of 10 tests passed.",
    )
    read_sources(runtime)
    source: dict[str, Any] = writer.get(f"/projects/{started.project_id}/sources").json()[0]
    return source


def _segment(source: dict[str, Any]) -> dict[str, Any]:
    return {"source_id": source["id"], "revision_ordinal": 1, "segment_ordinal": 0}


def _whole(source: dict[str, Any]) -> dict[str, Any]:
    return {
        "source_id": source["id"],
        "revision_ordinal": 1,
        "segment_ordinal": None,
        "note": "A screenshot of the run.",
    }


# ---------------------------------------------------------------- leaving and coming back


def test_removing_the_mark_detaches_the_claim_and_keeps_everything_else(
    writer: Browser, runtime: Runtime
) -> None:
    started = _linked(writer, runtime)
    source = _read_source(writer, runtime, started)
    assert started.attach(**_whole(source)).status_code == 201
    before = started.claim()

    started.save(doc(heading(1, "Notes"), paragraph(2, "Nothing marked now.")), checkpoint=True)

    assert started.claims()["claims"] == []
    assert started.claims()["counts"]["needs_rechecking"] == 0
    (found,) = started.claims("detached")["claims"]
    assert (found["id"], found["attached"]) == (CLAIM, False)
    assert (found["state"], len(found["evidence"])) == (before["state"], 1)
    assert started.history()[-1] == ("detached", "The sentence was removed from the article.")
    with runtime.read_transaction() as session:
        assert session.get_one(Claim, CLAIM).detached_at is not None


def test_undoing_the_removal_brings_the_claim_back_with_its_judgement(
    writer: Browser, runtime: Runtime
) -> None:
    started = _linked(writer, runtime)
    started.save(doc(heading(1, "Notes"), paragraph(2, "Nothing marked now.")), checkpoint=True)

    started.save(article(), checkpoint=True)

    found = started.claim()
    assert (found["attached"], found["state"], found["reason"]) == (
        True,
        "evidence_linked",
        CHECKED,
    )
    assert started.history()[-2:] == [
        ("detached", "The sentence was removed from the article."),
        ("reattached", "The sentence is back in the article."),
    ]
    with runtime.read_transaction() as session:
        assert session.get_one(Claim, CLAIM).detached_at is None


def test_restoring_an_earlier_revision_reattaches_the_claim_as_it_was(
    writer: Browser, runtime: Runtime
) -> None:
    started = _linked(writer, runtime)
    started.save(doc(heading(1, "Notes"), paragraph(2, "Nothing marked now.")), checkpoint=True)
    assert started.claims()["claims"] == []

    restored = writer.post(f"{started.path}/revisions/1/restore", json={"base_etag": started.etag})

    assert restored.status_code == 200
    found = started.claim()
    assert (found["attached"], found["state"]) == (True, "evidence_linked")
    assert events_of(runtime)[-1].revision_ordinal == restored.json()["revision"]["ordinal"]
    assert started.history()[-1][0] == "reattached"


def test_restoring_a_revision_where_the_words_differ_asks_for_a_recheck(
    writer: Browser, runtime: Runtime
) -> None:
    started = _linked(writer, runtime)
    started.save(article(NINE), checkpoint=True)

    restored = writer.post(f"{started.path}/revisions/1/restore", json={"base_etag": started.etag})

    assert restored.status_code == 200
    assert started.state() == "evidence_linked"
    assert started.history()[-1] == (
        "edited",
        "The sentence is as it was when it was last checked.",
    )


def test_a_claim_marked_again_with_other_words_is_reattached_and_edited(
    writer: Browser, runtime: Runtime
) -> None:
    started = _linked(writer, runtime)
    started.save(doc(paragraph(2, "Gone.")), checkpoint=True)

    started.save(article(NINE), checkpoint=True)

    assert started.state() == "needs_rechecking"
    assert [kind for kind, _ in started.history()[-3:]] == ["detached", "reattached", "edited"]


# ---------------------------------------------------------------- somebody else's id


def test_a_mark_with_the_id_of_another_articles_claim_is_ignored(
    writer: Browser, runtime: Runtime
) -> None:
    owner = _linked(writer, runtime)
    before = (owner.claim(), [(e.kind, e.summary) for e in events_of(runtime)])
    intruder = Article(writer, runtime)

    intruder.save(article("9 of 10 something else entirely"))

    assert intruder.claims()["claims"] == []
    assert writer.get(intruder.url()).status_code == 404
    assert (owner.claim(), [(e.kind, e.summary) for e in events_of(runtime)]) == before
    with runtime.read_transaction() as session:
        assert session.get_one(Claim, CLAIM).article_id == owner.id


def test_a_mark_with_the_id_of_another_users_claim_is_ignored_too(
    writer: Browser, writer2: Browser, runtime: Runtime
) -> None:
    owner = _linked(writer, runtime)
    intruder = Article(writer2, runtime)

    intruder.save(article())

    assert intruder.claims()["claims"] == []
    assert owner.claim()["state"] == "evidence_linked"


def test_removing_a_foreign_mark_leaves_the_other_articles_claim_attached(
    writer: Browser, runtime: Runtime
) -> None:
    owner = _linked(writer, runtime)
    other = Article(writer, runtime, article())
    assert other.claims()["claims"] == []

    other.save(doc(paragraph(1, "Nothing.")))

    assert owner.claim()["attached"] is True


def test_a_mark_with_the_id_of_a_claim_of_another_article_of_the_project_is_ignored(
    writer: Browser, runtime: Runtime
) -> None:
    owner = _linked(writer, runtime)
    second = create_article(writer, owner.project)
    before = (owner.claim(), [(e.kind, e.summary) for e in events_of(runtime)])

    opened = open_document(writer, owner.project, second)
    saved(
        writer,
        owner.project,
        article("9 of 10 something else entirely"),
        opened["etag"],
        article=second,
    )

    second_claims = writer.get(f"{article_path(owner.project, second)}/claims").json()
    assert second_claims["claims"] == []
    assert (owner.claim(), [(e.kind, e.summary) for e in events_of(runtime)]) == before
    with runtime.read_transaction() as session:
        assert session.get_one(Claim, CLAIM).article_id == owner.id


# ---------------------------------------------------------------- a claim waiting to be marked


def test_a_claim_that_was_waiting_to_be_marked_is_attached_without_a_new_event(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime)
    anchor: PendingAnchor = {"block_id": "b000000002", "start": 20, "end": 40, "quote": PASSED}
    with runtime.transaction() as session:
        article_row = session.get_one(ArticleRow, started.id)
        pending = ClaimLedger(session).create_pending(
            article_row,
            text=PASSED,
            anchor=anchor,
            origin=ClaimOrigin.MODEL_CHECK,
            kind=ClaimKind.FACTUAL,
            summary="Found by a check.",
            revision_ordinal=1,
            now=runtime.clock(),
        )
        pending_id = pending.id

    waiting = started.claim(pending_id)
    assert (waiting["attached"], waiting["pending_anchor"], waiting["origin"]) == (
        False,
        anchor,
        "model_check",
    )
    assert started.claims()["claims"] == []

    started.save(article(PASSED, claim_id=pending_id))

    placed = started.claim(pending_id)
    assert (placed["attached"], placed["pending_anchor"], placed["state"]) == (
        True,
        None,
        "unchecked",
    )
    assert started.history(pending_id) == [("created", "Found by a check.")]


# ---------------------------------------------------------------- saves that do not reconcile


def test_a_save_refused_for_a_conflict_reconciles_nothing(
    writer: Browser, runtime: Runtime
) -> None:
    started = _linked(writer, runtime)
    stale_base = started.etag
    other_tab = doc(heading(1, "Edited in another tab"), claimed(2, CLAIM, PASSED))
    started.save(other_tab, checkpoint=True)

    refused = save(writer, started.project, article(NINE), stale_base)

    assert refused.status_code == 409
    assert started.claim()["text"] == PASSED
    assert started.state() == "evidence_linked"
    assert len(events_of(runtime)) == 2


def test_a_forced_save_reconciles_like_any_other(writer: Browser, runtime: Runtime) -> None:
    started = _linked(writer, runtime)

    forced = saved(writer, started.project, article(NINE), "an etag nobody has", force=True)

    assert forced["revision"]["ordinal"] == 2
    assert started.state() == "needs_rechecking"
    assert events_of(runtime)[-1].revision_ordinal == 2


def test_a_checkpoint_on_an_already_stored_document_reconciles_nothing(
    writer: Browser, runtime: Runtime
) -> None:
    started = _linked(writer, runtime)
    events = len(events_of(runtime))

    started.save(article(), checkpoint=True)

    assert len(events_of(runtime)) == events


# ---------------------------------------------------------------- autosave coalescing


def test_autosaves_into_one_revision_keep_the_events_in_step_with_it(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    started = _linked(writer, runtime)
    started.save(article("6 of 10 tests"), checkpoint=False)
    clock.advance(minutes=1)
    started.save(article("6 of 10 tests pass"))
    clock.advance(minutes=1)
    started.save(article(PASSED))

    assert [r["ordinal"] for r in revisions(writer, started.project)] == [2, 1]
    assert [(e.sequence, e.revision_ordinal) for e in events_of(runtime)] == [
        (1, 1),
        (2, 1),
        (3, 2),
        (4, 2),
        (5, 2),
    ]
    assert started.state() == "evidence_linked"
    assert [kind for kind, _ in started.history()] == [
        "created",
        "checked",
        "edited",
        "edited",
        "edited",
    ]


def test_a_checkpoint_starts_a_revision_and_the_events_name_it(
    writer: Browser, runtime: Runtime
) -> None:
    started = _linked(writer, runtime)

    started.save(article(NINE))
    started.save(article("8 of 10 tests passed"), checkpoint=True)

    assert [e.revision_ordinal for e in events_of(runtime)[-2:]] == [2, 3]


# ---------------------------------------------------------------- cost


def _selects(runtime: Runtime, action: Callable[[], object]) -> int:
    statements: list[str] = []

    def record(*arguments: object) -> None:
        statements.append(str(arguments[2]))

    event.listen(runtime.engine, "before_cursor_execute", record)
    try:
        action()
    finally:
        event.remove(runtime.engine, "before_cursor_execute", record)
    return sum(1 for statement in statements if statement.lstrip().upper().startswith("SELECT"))


def _many(count: int, sentence: str, prefix: str) -> dict[str, Any]:
    return doc(
        *(
            claimed(number + 1, f"{prefix}{number:09d}", f"{sentence} {number}")
            for number in range(count)
        )
    )


def test_reconciling_hundreds_of_claims_takes_as_many_queries_as_reconciling_a_few(
    writer: Browser, runtime: Runtime
) -> None:
    few, many = Article(writer, runtime), Article(writer, runtime)

    created = (
        _selects(runtime, lambda: few.save(_many(5, "Count", "f"))),
        _selects(runtime, lambda: many.save(_many(500, "Count", "m"))),
    )
    edited = (
        _selects(runtime, lambda: few.save(_many(5, "Total", "f"))),
        _selects(runtime, lambda: many.save(_many(500, "Total", "m"))),
    )
    removed = (
        _selects(runtime, lambda: few.save(doc(paragraph(1, "None.")))),
        _selects(runtime, lambda: many.save(doc(paragraph(1, "None.")))),
    )

    assert created[0] == created[1]
    assert edited[0] == edited[1]
    assert removed[0] == removed[1]
    with runtime.read_transaction() as session:
        assert session.execute(select(func.count()).select_from(Claim)).scalar_one() == 505
        edits = session.execute(
            select(func.count()).select_from(ClaimEvent).where(ClaimEvent.kind == "edited")
        ).scalar_one()
    assert edits == 505


def test_the_hundreds_of_claims_are_all_marked_and_counted(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime)

    started.save(_many(500, "Count", "m"))

    listed = started.claims()
    assert (len(listed["claims"]), listed["counts"]["unchecked"]) == (500, 500)
    assert {found["text"] for found in listed["claims"]} == {f"Count {n}" for n in range(500)}
