"""Writing results: nothing that changed while the check ran is overwritten."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from account_helpers import START, Browser, SteppedClock
from checking_helpers import (
    PASSED,
    RERANKER_LINE,
    add_source,
    replace_source,
    started,
)
from claim_helpers import CLAIM, Article, article, passage
from document_helpers import block_id, claimed, doc, paragraph
from groundscribe.app.runtime import Runtime
from groundscribe.checking.apply import Tally, apply_judgements
from groundscribe.checking.detection import Proposal
from groundscribe.checking.retrieval import Subject
from groundscribe.checking.snapshot import Snapshot, take_snapshot
from groundscribe.checking.verdicts import NOT_FACTUAL, Judgement, Link
from groundscribe.claims.enums import CheckOutcome, ClaimKind, ClaimState, EvidenceStance
from groundscribe.claims.models import Claim
from groundscribe.document import Document
from groundscribe.document.utf16 import utf16_length, utf16_offset
from groundscribe.llm.fake import FakeLLMClient
from project_helpers import open_document
from source_helpers import source

BLOCK_TEXT = f"We reran the suite and {PASSED} at night."


def _snapshot(run: Article) -> Snapshot:
    user = run.browser.user()
    assert user is not None
    with run.runtime.read_transaction() as session:
        taken = take_snapshot(session, run.runtime, user_id=user["id"], article_id=run.id)
    assert taken is not None
    return taken


def _apply(
    run: Article, snapshot: Snapshot, *judgements: Judgement, now: datetime = START
) -> Tally:
    with run.runtime.transaction() as session:
        return apply_judgements(session, snapshot, judgements, blobs=run.runtime.blobs, now=now)


def _claim_subject(snapshot: Snapshot, claim_id: str = CLAIM) -> Subject:
    (view,) = [view for view in snapshot.claims if view.id == claim_id]
    return Subject(view.text, view, None, ())


def _supports(
    subject: Subject, snapshot: Snapshot, ordinal: int = 0, quote: str = PASSED
) -> Judgement:
    (segment,) = [
        s for s in snapshot.segments if (s.source_name, s.ordinal) == ("eval-run-notes.md", ordinal)
    ]
    return Judgement(
        subject,
        CheckOutcome.EVIDENCE_LINKED,
        "The source reports the same count.",
        ClaimKind.FACTUAL,
        "Checked: supported by eval-run-notes.md, line 1.",
        Link(segment, quote, EvidenceStance.SUPPORTS),
    )


def _unsupported(subject: Subject) -> Judgement:
    return Judgement(
        subject,
        CheckOutcome.UNSUPPORTED,
        "The sources give no such figure.",
        ClaimKind.FACTUAL,
        "Checked: not supported by the supplied sources.",
    )


def _proposal(text: str = BLOCK_TEXT, number: int = 2, quote: str = PASSED) -> Proposal:
    start = utf16_offset(text, text.index(quote))
    return Proposal(block_id(number), start, start + utf16_length(quote), quote, text)


def _proposed(proposal: Proposal, snapshot: Snapshot) -> Judgement:
    return _supports(Subject(proposal.quote, None, proposal, ()), snapshot)


def _claims(run: Article) -> list[Claim]:
    with run.runtime.read_transaction() as session:
        return list(session.scalars(select(Claim).where(Claim.article_id == run.id)))


# ---------------------------------------------------------------- the claims of the article


async def test_a_result_for_a_sentence_that_was_changed_meanwhile_is_discarded(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    snapshot = _snapshot(run)
    run.save(article("9 of 10 tests passed"), checkpoint=True)

    tally = _apply(run, snapshot, _supports(_claim_subject(snapshot), snapshot))

    assert tally == Tally(discarded=1)
    found = run.claim()
    assert (found["state"], found["checked_at"], found["evidence"]) == ("unchecked", None, [])
    assert [kind for kind, _ in run.history()] == ["created", "edited"]


async def test_a_result_for_a_claim_whose_mark_was_removed_meanwhile_is_discarded(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    snapshot = _snapshot(run)
    run.save(doc(paragraph(2, "The mark is gone.")), checkpoint=True)

    tally = _apply(run, snapshot, _unsupported(_claim_subject(snapshot)))

    assert tally == Tally(discarded=1)
    assert run.claims("detached")["claims"][0]["checked_at"] is None


async def test_a_result_for_a_deleted_project_is_discarded(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    snapshot = _snapshot(run)
    assert writer.delete(f"/projects/{run.project_id}").status_code == 204

    assert _apply(run, snapshot, _unsupported(_claim_subject(snapshot))) == Tally(discarded=1)


async def test_an_assessment_is_recorded_at_the_revision_read_by_the_model_in_the_history(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    snapshot = _snapshot(run)

    tally = _apply(run, snapshot, _supports(_claim_subject(snapshot), snapshot))

    assert tally == Tally(checked=1)
    found = run.claim()
    assert (found["state"], found["checked_revision_ordinal"], found["checked_by"]) == (
        "evidence_linked",
        1,
        "example-model via My endpoint",
    )
    events = run.claim()["events"]
    assert [(e["kind"], e["actor"]) for e in events] == [
        ("created", "author"),
        ("checked", "model"),
        ("evidence_attached", "model"),
    ]
    assert events[-1]["summary"] == "A check linked eval-run-notes.md, line 1."


async def test_a_finished_check_does_not_make_the_claim_look_edited_after_it(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    snapshot = _snapshot(run)
    edited_at = run.claim()["updated_at"]

    _apply(run, snapshot, _unsupported(_claim_subject(snapshot)), now=START + timedelta(minutes=3))

    found = run.claim()
    assert found["state"] == "unsupported"
    assert found["updated_at"] == edited_at
    assert datetime.fromisoformat(found["updated_at"]) <= datetime.fromisoformat(
        found["checked_at"]
    )


async def test_an_edit_after_a_finished_check_is_later_than_the_check(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient, clock: SteppedClock
) -> None:
    run = await started(writer, check_runtime, article())
    snapshot = _snapshot(run)
    _apply(run, snapshot, _unsupported(_claim_subject(snapshot)), now=START + timedelta(minutes=3))

    clock.advance(minutes=10)
    run.save(article("9 of 10 tests passed"), checkpoint=True)

    found = run.claim()
    assert found["state"] == "needs_rechecking"
    assert datetime.fromisoformat(found["updated_at"]) > datetime.fromisoformat(found["checked_at"])


async def test_a_recheck_replaces_the_models_link_and_keeps_the_writers_own(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    (notes,) = writer.get(f"/projects/{run.project_id}/sources").json()
    found = source(writer, run.project_id, notes["id"])
    assert run.attach(CLAIM, **passage(found, 1, note="Where the failures are")).status_code == 201
    snapshot = _snapshot(run)
    subject = _claim_subject(snapshot)
    _apply(run, snapshot, _supports(subject, snapshot, ordinal=0))
    snapshot = _snapshot(run)
    subject = _claim_subject(snapshot)

    _apply(run, snapshot, _supports(subject, snapshot, ordinal=2, quote=RERANKER_LINE))

    links = [(e["segment_ordinal"], e["attached_by"], e["stance"]) for e in run.claim()["evidence"]]
    assert sorted(links) == [(1, "author", "cited"), (2, "model", "supports")]
    assert (
        "evidence_removed",
        "A check removed the link to eval-run-notes.md, line 1.",
    ) in run.history()


async def test_a_recheck_that_finds_the_same_passage_keeps_its_link_and_adds_nothing_to_the_history(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    snapshot = _snapshot(run)
    subject = _claim_subject(snapshot)
    _apply(run, snapshot, _supports(subject, snapshot))
    (first,) = run.claim()["evidence"]
    snapshot = _snapshot(run)
    subject = _claim_subject(snapshot)

    _apply(run, snapshot, _supports(subject, snapshot, quote="6 of 10"))

    (again,) = run.claim()["evidence"]
    assert (again["id"], again["quote"]) == (first["id"], "6 of 10")
    assert [kind for kind, _ in run.history()] == [
        "created",
        "checked",
        "evidence_attached",
        "checked",
    ]


async def test_a_recheck_that_finds_no_support_removes_the_models_link(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    snapshot = _snapshot(run)
    subject = _claim_subject(snapshot)
    _apply(run, snapshot, _supports(subject, snapshot))
    snapshot = _snapshot(run)
    subject = _claim_subject(snapshot)

    _apply(run, snapshot, _unsupported(subject))

    found = run.claim()
    assert (found["state"], found["evidence"]) == ("unsupported", [])


async def test_a_result_resting_on_a_passage_of_a_source_replaced_meanwhile_is_discarded(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    snapshot = _snapshot(run)
    (notes,) = writer.get(f"/projects/{run.project_id}/sources").json()
    await replace_source(
        run, source(writer, run.project_id, notes["id"]), b"Nothing of the sort.\n"
    )

    tally = _apply(run, snapshot, _supports(_claim_subject(snapshot), snapshot))

    assert tally == Tally(discarded=1)
    assert (run.claim()["checked_at"], run.claim()["evidence"]) == (None, [])


async def test_a_result_resting_on_a_source_that_became_a_draft_is_discarded(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    snapshot = _snapshot(run)
    (notes,) = writer.get(f"/projects/{run.project_id}/sources").json()
    assert (
        writer.patch(
            f"/projects/{run.project_id}/sources/{notes['id']}", json={"role": "draft"}
        ).status_code
        == 200
    )

    assert _apply(run, snapshot, _supports(_claim_subject(snapshot), snapshot)) == Tally(
        discarded=1
    )


async def test_a_result_for_a_claim_whose_links_the_writer_filled_is_discarded(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    many = await add_source(
        run, "runs.md", "\n\n".join(f"Run {n}: {PASSED}." for n in range(10)).encode()
    )
    for ordinal in range(10):
        assert run.attach(CLAIM, **passage(many, ordinal)).status_code == 201
    snapshot = _snapshot(run)

    tally = _apply(run, snapshot, _supports(_claim_subject(snapshot), snapshot))

    assert tally == Tally(discarded=1)
    assert len(run.claim()["evidence"]) == 10


async def test_a_resolved_claim_gets_the_assessment_and_stays_resolved(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    snapshot = _snapshot(run)
    assert run.resolve(CLAIM, reason="source_wrong").status_code == 200

    _apply(run, snapshot, _supports(_claim_subject(snapshot), snapshot))

    found = run.claim()
    assert (found["state"], found["resolution"]["reason"]) == ("resolved", "source_wrong")
    assert found["checked_by"] == "example-model via My endpoint"


async def test_text_that_is_not_a_factual_claim_is_left_unchecked_and_kept_apart_from_findings(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    snapshot = _snapshot(run)
    opinion = Judgement(
        _claim_subject(snapshot),
        CheckOutcome.UNCHECKED,
        NOT_FACTUAL,
        ClaimKind.OPINION,
        "Checked: read as opinion or interpretation.",
    )

    _apply(run, snapshot, opinion)

    found = run.claim()
    assert (found["state"], found["kind"], found["reason"]) == ("unchecked", "opinion", NOT_FACTUAL)


async def test_a_claim_read_as_not_factual_is_dated_by_the_check_and_not_changed_by_it(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    snapshot = _snapshot(run)
    edited_at = run.claim()["updated_at"]
    opinion = Judgement(
        _claim_subject(snapshot),
        CheckOutcome.UNCHECKED,
        NOT_FACTUAL,
        ClaimKind.OPINION,
        "Checked: read as opinion or interpretation.",
    )

    _apply(run, snapshot, opinion, now=START + timedelta(minutes=3))

    (row,) = _claims(run)
    assert (row.state, row.kind, row.checked_state) == (
        ClaimState.UNCHECKED,
        ClaimKind.OPINION,
        CheckOutcome.UNCHECKED,
    )
    assert row.checked_at is not None
    assert row.checked_at.replace(tzinfo=None) == snapshot.taken_at.replace(tzinfo=None)
    assert run.claim()["updated_at"] == edited_at
    assert datetime.fromisoformat(edited_at) <= datetime.fromisoformat(run.claim()["checked_at"])


# ---------------------------------------------------------------- claims the check found


def _sentence_article() -> Document:
    return doc(
        paragraph(2, BLOCK_TEXT),
        paragraph(3, "The reranker was on for this run, so we kept it."),
        paragraph(4, "Latency stayed under 200 ms at the 95th percentile."),
    )


async def test_a_claim_the_check_found_is_made_with_its_assessment_and_waits_to_be_marked(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, _sentence_article())
    snapshot = _snapshot(run)
    proposal = _proposal()

    tally = _apply(run, snapshot, _proposed(proposal, snapshot))

    assert tally == Tally(checked=1, proposed=1)
    listed = run.claims()
    assert listed["claims"] == []
    assert listed["counts"]["evidence_linked"] == 0
    (found,) = listed["pending"]
    assert (found["text"], found["state"], found["origin"], found["attached"]) == (
        PASSED,
        "evidence_linked",
        "model_check",
        False,
    )
    assert found["pending_anchor"] == {
        "block_id": block_id(2),
        "start": proposal.start,
        "end": proposal.end,
        "quote": PASSED,
    }
    assert [(e["segment_ordinal"], e["attached_by"]) for e in found["evidence"]] == [(0, "model")]
    assert [(e["kind"], e["actor"]) for e in run.claim(found["id"])["events"]] == [
        ("created", "model"),
        ("checked", "model"),
        ("evidence_attached", "model"),
    ]
    assert run.claim(found["id"])["events"][0]["summary"] == (
        "Found by a check as a factual statement."
    )


async def test_a_claim_the_check_found_in_a_paragraph_that_changed_meanwhile_is_discarded(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, _sentence_article())
    snapshot = _snapshot(run)
    proposal = _proposal()
    run.save(
        doc(
            paragraph(2, BLOCK_TEXT + " Then it got worse."),
            paragraph(3, "The reranker was on for this run, so we kept it."),
        ),
        checkpoint=True,
    )

    tally = _apply(run, snapshot, _proposed(proposal, snapshot))

    assert tally == Tally(discarded=1)
    assert _claims(run) == []


async def test_a_claim_the_check_found_where_the_writer_has_marked_a_claim_meanwhile_is_discarded(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, _sentence_article())
    snapshot = _snapshot(run)
    proposal = _proposal()
    run.save(
        doc(claimed(2, CLAIM, PASSED, before="We reran the suite and ", after=" at night.")),
        checkpoint=True,
    )

    tally = _apply(run, snapshot, _proposed(proposal, snapshot))

    assert tally == Tally(discarded=1)
    assert [claim.id for claim in _claims(run)] == [CLAIM]


async def test_a_claim_the_check_found_over_a_passage_that_is_gone_is_discarded(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, _sentence_article())
    snapshot = _snapshot(run)
    (notes,) = writer.get(f"/projects/{run.project_id}/sources").json()
    await replace_source(
        run, source(writer, run.project_id, notes["id"]), b"Nothing of the sort.\n"
    )

    assert _apply(run, snapshot, _proposed(_proposal(), snapshot)) == Tally(discarded=1)
    assert _claims(run) == []


async def test_text_that_turns_out_not_to_be_a_claim_is_never_made_one(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, _sentence_article())
    snapshot = _snapshot(run)
    opinion = Judgement(
        Subject(PASSED, None, _proposal(), ()),
        CheckOutcome.UNCHECKED,
        NOT_FACTUAL,
        ClaimKind.INTERPRETATION,
        "Checked: read as opinion or interpretation.",
    )

    tally = _apply(run, snapshot, opinion)

    assert tally == Tally(dropped=1)
    assert _claims(run) == []


async def test_a_claim_found_with_no_passage_to_rest_on_is_made_unsupported(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, _sentence_article())
    snapshot = _snapshot(run)
    proposal = _proposal(quote=PASSED)
    judgement = _unsupported(Subject(PASSED, None, proposal, ()))

    assert _apply(run, snapshot, judgement) == Tally(checked=1, proposed=1)
    (found,) = run.claims()["pending"]
    assert (found["state"], found["evidence"]) == ("unsupported", [])


async def test_proposals_that_were_never_marked_are_removed_when_stale_or_when_their_text_changed(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, _sentence_article())
    snapshot = _snapshot(run)
    reranker = "The reranker was on for this run"
    latency = "Latency stayed under 200 ms"
    old = _proposed(_proposal(), snapshot)
    changed = _proposed(
        _proposal("The reranker was on for this run, so we kept it.", 3, reranker), snapshot
    )
    _apply(run, snapshot, old, now=START)
    _apply(run, snapshot, changed, now=START + timedelta(minutes=30))
    assert [claim["text"] for claim in run.claims()["pending"]] == [PASSED, reranker]
    run.save(
        doc(
            paragraph(2, BLOCK_TEXT),
            paragraph(3, "We dropped the reranker after all."),
            paragraph(4, "Latency stayed under 200 ms at the 95th percentile."),
        ),
        checkpoint=True,
    )
    fresh = _proposed(
        _proposal("Latency stayed under 200 ms at the 95th percentile.", 4, latency), snapshot
    )

    tally = _apply(run, snapshot, fresh, now=START + timedelta(minutes=31))

    assert tally == Tally(checked=1, proposed=1)
    assert [claim["text"] for claim in run.claims()["pending"]] == [latency]
    assert [claim.text for claim in _claims(run)] == [latency]


async def test_a_proposal_that_is_not_yet_thirty_minutes_old_is_kept(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, _sentence_article())
    snapshot = _snapshot(run)
    first = _proposed(_proposal(), snapshot)
    second = _proposed(
        _proposal("Latency stayed under 200 ms at the 95th percentile.", 4, "Latency stayed"),
        snapshot,
    )
    _apply(run, snapshot, first, now=START)

    _apply(run, snapshot, second, now=START + timedelta(minutes=29))

    assert [claim["text"] for claim in run.claims()["pending"]] == [PASSED, "Latency stayed"]


async def test_nothing_waiting_to_be_marked_is_proposed_again_while_it_waits(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, _sentence_article())
    snapshot = _snapshot(run)
    _apply(run, snapshot, _proposed(_proposal(), snapshot))

    tally = _apply(
        run, snapshot, _proposed(_proposal(), snapshot), now=START + timedelta(minutes=1)
    )

    assert tally == Tally(discarded=1)
    assert len(run.claims()["pending"]) == 1


async def test_a_claim_the_writer_placed_stops_being_a_proposal_when_the_article_is_saved(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, _sentence_article())
    snapshot = _snapshot(run)
    _apply(run, snapshot, _proposed(_proposal(), snapshot))
    (pending,) = run.claims()["pending"]

    run.save(
        doc(
            claimed(2, pending["id"], PASSED, before="We reran the suite and ", after=" at night."),
            paragraph(3, "The reranker was on for this run, so we kept it."),
            paragraph(4, "Latency stayed under 200 ms at the 95th percentile."),
        ),
        checkpoint=True,
    )

    listed = run.claims()
    assert listed["pending"] == []
    (placed,) = listed["claims"]
    assert (placed["id"], placed["attached"], placed["pending_anchor"], placed["state"]) == (
        pending["id"],
        True,
        None,
        "evidence_linked",
    )
    assert open_document(writer, run.project)["revision"]["ordinal"] == 2


def test_tallies_add_up() -> None:
    total = Tally(checked=1, proposed=1)

    total.add(Tally(checked=2, discarded=1, dropped=3))

    assert total == Tally(checked=3, proposed=1, discarded=1, dropped=3)


async def test_nothing_judged_changes_nothing(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())

    assert _apply(run, _snapshot(run)) == Tally()


async def test_a_result_resting_on_a_source_deleted_meanwhile_is_discarded(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    snapshot = _snapshot(run)
    (notes,) = writer.get(f"/projects/{run.project_id}/sources").json()
    assert writer.delete(f"/projects/{run.project_id}/sources/{notes['id']}").status_code == 204

    assert _apply(run, snapshot, _supports(_claim_subject(snapshot), snapshot)) == Tally(
        discarded=1
    )


# ------------------------------------------------------- links the writer changed meanwhile


async def test_a_result_for_a_claim_the_writer_linked_a_passage_to_meanwhile_is_discarded(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    snapshot = _snapshot(run)
    found = _only_source(writer, run)
    assert run.attach(CLAIM, **passage(found, 2)).status_code == 201

    tally = _apply(run, snapshot, _supports(_claim_subject(snapshot), snapshot))

    assert tally == Tally(discarded=1)
    now = run.claim()
    assert (now["state"], now["checked_at"]) == ("needs_rechecking", None)
    assert [(e["attached_by"], e["stance"]) for e in now["evidence"]] == [("author", "cited")]


async def test_a_result_for_a_claim_the_writer_took_a_link_off_meanwhile_is_discarded(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    found = _only_source(writer, run)
    assert run.attach(CLAIM, **passage(found, 2)).status_code == 201
    (link,) = run.claim()["evidence"]
    snapshot = _snapshot(run)
    assert writer.delete(run.url(CLAIM, "evidence", link["id"])).status_code == 200

    tally = _apply(run, snapshot, _unsupported(_claim_subject(snapshot)))

    assert tally == Tally(discarded=1)
    assert run.claim()["checked_at"] is None


async def test_a_result_for_a_claim_whose_link_went_stale_meanwhile_is_discarded(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    found = _only_source(writer, run)
    assert run.attach(CLAIM, **passage(found, 2)).status_code == 201
    snapshot = _snapshot(run)
    await replace_source(run, found, b"Nothing of the sort.\n")

    tally = _apply(run, snapshot, _unsupported(_claim_subject(snapshot)))

    assert tally == Tally(discarded=1)
    assert run.state() == "needs_rechecking"


async def test_a_result_for_a_claim_whose_links_are_as_they_were_read_is_recorded(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    assert run.attach(CLAIM, **passage(_only_source(writer, run), 2)).status_code == 201
    snapshot = _snapshot(run)

    tally = _apply(run, snapshot, _unsupported(_claim_subject(snapshot)))

    assert tally == Tally(checked=1)
    assert run.state() == "unsupported"


def _only_source(writer: Browser, run: Article) -> dict[str, Any]:
    (notes,) = writer.get(f"/projects/{run.project_id}/sources").json()
    return source(writer, run.project_id, notes["id"])


# ------------------------------------------------- a verdict that rests on the writer's link


def _links(run: Article) -> list[tuple[int | None, str, str, str | None]]:
    return [
        (e["segment_ordinal"], e["attached_by"], e["stance"], e["quote"])
        for e in run.claim()["evidence"]
    ]


async def test_a_verdict_resting_on_the_writers_link_shows_on_that_link_and_adds_none(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    assert run.attach(CLAIM, **passage(_only_source(writer, run), 0)).status_code == 201
    snapshot = _snapshot(run)

    tally = _apply(run, snapshot, _supports(_claim_subject(snapshot), snapshot))

    assert tally == Tally(checked=1)
    assert run.state() == "evidence_linked"
    assert _links(run) == [(0, "author", "supports", PASSED)]
    assert run.history()[-1] == (
        "checked",
        "A check read your link to eval-run-notes.md, line 1 as supporting the sentence.",
    )


async def test_a_verdict_that_contradicts_resting_on_the_writers_link_says_so_on_it(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    assert run.attach(CLAIM, **passage(_only_source(writer, run), 0)).status_code == 201
    snapshot = _snapshot(run)
    subject = _claim_subject(snapshot)
    (segment,) = [s for s in snapshot.segments if s.ordinal == 0]
    contradicted = Judgement(
        subject,
        CheckOutcome.CONTRADICTED,
        "The source reports a different count.",
        ClaimKind.FACTUAL,
        "Checked: contradicted by eval-run-notes.md, line 1.",
        Link(segment, PASSED, EvidenceStance.CONTRADICTS),
    )

    _apply(run, snapshot, contradicted)

    assert run.state() == "contradicted"
    assert _links(run) == [(0, "author", "contradicts", PASSED)]
    assert run.history()[-1][1] == (
        "A check read your link to eval-run-notes.md, line 1 as disagreeing with the sentence."
    )


async def test_the_writers_link_is_a_citation_with_their_quote_again_when_no_check_rests_on_it(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    found = _only_source(writer, run)
    assert run.attach(CLAIM, **passage(found, 0, quote="6 of 10")).status_code == 201
    snapshot = _snapshot(run)
    _apply(run, snapshot, _supports(_claim_subject(snapshot), snapshot))
    assert _links(run) == [(0, "author", "supports", PASSED)]
    snapshot = _snapshot(run)

    _apply(run, snapshot, _unsupported(_claim_subject(snapshot)))

    assert run.state() == "unsupported"
    assert _links(run) == [(0, "author", "cited", "6 of 10")]
    assert run.history()[-1][1] == (
        "A check no longer rests on your link to eval-run-notes.md, line 1, "
        "so it is a citation again."
    )


async def test_a_link_the_writer_gave_no_quote_goes_back_to_none(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    assert run.attach(CLAIM, **passage(_only_source(writer, run), 0)).status_code == 201
    snapshot = _snapshot(run)
    _apply(run, snapshot, _supports(_claim_subject(snapshot), snapshot))
    snapshot = _snapshot(run)

    _apply(run, snapshot, _unsupported(_claim_subject(snapshot)))

    assert _links(run) == [(0, "author", "cited", None)]


async def test_a_verdict_resting_on_another_passage_leaves_the_writers_link_a_citation(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    assert run.attach(CLAIM, **passage(_only_source(writer, run), 1, quote="Q3")).status_code == 201
    snapshot = _snapshot(run)
    _apply(run, snapshot, _supports(_claim_subject(snapshot), snapshot, ordinal=1, quote="Q3"))
    assert _links(run) == [(1, "author", "supports", "Q3")]
    snapshot = _snapshot(run)

    _apply(run, snapshot, _supports(_claim_subject(snapshot), snapshot, ordinal=0))

    assert sorted(_links(run)) == [(0, "model", "supports", PASSED), (1, "author", "cited", "Q3")]


async def test_rechecking_on_the_same_writers_link_changes_nothing_and_adds_no_history(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    assert run.attach(CLAIM, **passage(_only_source(writer, run), 0)).status_code == 201
    snapshot = _snapshot(run)
    _apply(run, snapshot, _supports(_claim_subject(snapshot), snapshot))
    before = run.history()
    snapshot = _snapshot(run)

    _apply(run, snapshot, _supports(_claim_subject(snapshot), snapshot))

    assert run.history()[: len(before)] == before
    assert [kind for kind, _ in run.history()[len(before) :]] == ["checked"]
    assert _links(run) == [(0, "author", "supports", PASSED)]


async def test_the_writer_can_still_remove_a_link_a_check_rests_on(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    assert run.attach(CLAIM, **passage(_only_source(writer, run), 0)).status_code == 201
    snapshot = _snapshot(run)
    _apply(run, snapshot, _supports(_claim_subject(snapshot), snapshot))
    (link,) = run.claim()["evidence"]

    assert writer.delete(run.url(CLAIM, "evidence", link["id"])).status_code == 200

    assert (run.state(), _links(run)) == ("needs_rechecking", [])


async def test_a_verdict_resting_on_one_of_ten_links_the_writer_holds_is_recorded(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    many = await add_source(
        run, "runs.md", "\n\n".join(f"Run {n}: {PASSED}." for n in range(10)).encode()
    )
    for ordinal in range(10):
        assert run.attach(CLAIM, **passage(many, ordinal)).status_code == 201
    snapshot = _snapshot(run)
    subject = _claim_subject(snapshot)
    (segment,) = [s for s in snapshot.segments if (s.source_name, s.ordinal) == ("runs.md", 3)]
    on_a_held_link = Judgement(
        subject,
        CheckOutcome.EVIDENCE_LINKED,
        "The source reports the same count.",
        ClaimKind.FACTUAL,
        "Checked: supported by runs.md, paragraph 4.",
        Link(segment, PASSED, EvidenceStance.SUPPORTS),
    )

    tally = _apply(run, snapshot, on_a_held_link)

    assert tally == Tally(checked=1)
    assert run.state() == "evidence_linked"
    assert len(run.claim()["evidence"]) == 10
    assert (3, "author", "supports", PASSED) in _links(run)
