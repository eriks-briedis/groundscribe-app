"""A changed or removed source makes the judgements that rested on it stale."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import select

from account_helpers import Browser
from claim_helpers import CLAIM, NOTES, OTHER, Article, article, events_of, passage, two_claims
from groundscribe.app.runtime import Runtime
from groundscribe.claims.enums import CheckOutcome
from groundscribe.claims.models import ClaimEvidence
from groundscribe.jobs.models import Job
from source_helpers import read_sources, replace, uploaded

CHANGED = "The passage changed after this was last checked."
PASSAGE_CHANGED = "The source passage changed after this was last checked."
SOURCE_GONE = "The linked source is no longer available."

#: The same file with the linked sentence changed.
NINE = NOTES.replace("6 of 10", "9 of 10").encode()
#: The same file with a new passage in front of the linked one.
MOVED = ("# Run\n\nA new note about the run.\n\n" + NOTES.split("\n\n", 1)[1]).encode()


def _linked(writer: Browser, runtime: Runtime) -> tuple[Article, dict[str, Any]]:
    """A claim a check found evidence-linked, resting on the second passage of a source."""
    started = Article(writer, runtime, two_claims())
    notes = started.add_source()
    assert started.attach(**passage(notes, 1)).status_code == 201
    started.check(CheckOutcome.EVIDENCE_LINKED, reason="The passage gives the same count.")
    return started, notes


def _links(runtime: Runtime) -> list[tuple[int, int | None, bool]]:
    with runtime.read_transaction() as session:
        return [
            (link.source_revision_ordinal, link.segment_ordinal, link.stale)
            for link in session.scalars(select(ClaimEvidence).order_by(ClaimEvidence.created_at))
        ]


# ---------------------------------------------------------------- a changed passage


def test_a_replaced_source_whose_linked_passage_changed_makes_the_link_stale(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)

    started.replace_source(notes, NINE)

    found = started.claim()
    assert (found["state"], found["reason"]) == ("needs_rechecking", PASSAGE_CHANGED)
    assert [(link["stale"], link["source_revision_ordinal"]) for link in found["evidence"]] == [
        (True, 1)
    ]
    assert started.history()[-1] == (
        "source_changed",
        "eval-run-notes.md was replaced and the linked passage changed.",
    )


def test_the_event_is_the_systems_and_names_the_current_revision_of_the_article(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    started.save(article(), checkpoint=True)
    started.save({**article(), "content": [*article()["content"], {"type": "horizontalRule"}]})

    started.replace_source(notes, NINE)

    last = events_of(runtime)[-1]
    assert (last.kind.value, last.actor.value, last.revision_ordinal) == (
        "source_changed",
        "system",
        3,
    )


def test_a_contradicted_claim_whose_passage_changed_is_to_be_rechecked(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    started.check(CheckOutcome.CONTRADICTED)

    started.replace_source(notes, NINE)

    assert started.state() == "needs_rechecking"


@pytest.mark.parametrize("outcome", [CheckOutcome.UNSUPPORTED, CheckOutcome.UNCHECKED])
def test_a_claim_that_did_not_rest_on_the_passage_keeps_its_state_and_gets_no_event(
    writer: Browser, runtime: Runtime, outcome: CheckOutcome
) -> None:
    started, notes = _linked(writer, runtime)
    started.check(outcome)
    events = started.history()

    started.replace_source(notes, NINE)

    assert (started.state(), started.history()) == (outcome.value, events)
    assert [link["stale"] for link in started.claim()["evidence"]] == [True]


def test_a_resolved_claim_is_reopened_when_its_passage_changes(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    started.check(CheckOutcome.CONTRADICTED)
    assert started.resolve(reason="source_wrong").status_code == 200

    started.replace_source(notes, NINE)

    found = started.claim()
    assert (found["state"], found["reason"], found["resolution"]) == (
        "needs_rechecking",
        PASSAGE_CHANGED,
        None,
    )
    assert [kind for kind, _ in started.history()[-2:]] == ["source_changed", "reopened"]


def test_a_claim_waiting_for_a_recheck_stays_so_when_its_passage_changes(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    started.save(article("9 of 10 tests passed"))
    events = started.history()

    started.replace_source(notes, NINE)

    found = started.claim()
    assert found["state"] == "needs_rechecking"
    assert started.history() == events
    assert found["evidence"][0]["stale"] is True


# ---------------------------------------------------------------- a passage that stayed


def test_a_passage_that_only_moved_is_followed_and_the_claim_is_left_alone(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    before = started.claim()

    started.replace_source(notes, MOVED)

    found = started.claim()
    (link,) = found["evidence"]
    assert (link["source_revision_ordinal"], link["segment_ordinal"], link["stale"]) == (
        2,
        2,
        False,
    )
    assert link["segment_text"] == "Suite: retrieval-v2. 6 of 10 tests passed."
    assert link["locator"] == {"line_start": 5, "line_end": 5}
    assert (found["state"], found["reason"]) == (before["state"], before["reason"])
    assert started.history() == [
        ("created", "Marked as a claim."),
        ("evidence_attached", "You linked eval-run-notes.md, line 3."),
        ("checked", "Checked: evidence_linked"),
    ]


def test_a_passage_that_did_not_move_follows_the_new_revision_too(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)

    revision = started.replace_source(notes, (NOTES + "\nA last line.\n").encode())

    assert revision["revision"]["ordinal"] == 2
    assert _links(runtime) == [(2, 1, False)]
    assert started.state() == "evidence_linked"


def test_a_link_follows_its_passage_through_several_replacements(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)

    started.replace_source(notes, MOVED)
    started.replace_source(notes, MOVED + b"\nMore.\n")

    assert _links(runtime) == [(3, 2, False)]


def test_a_passage_that_comes_twice_stays_where_it_was(writer: Browser, runtime: Runtime) -> None:
    started = Article(writer, runtime, two_claims())
    notes = started.add_source(data=b"Same line.\n\nSame line.\n\nOther.")
    started.attach(**passage(notes, 1))

    started.replace_source(notes, b"Same line.\n\nSame line.\n\nOther.\n\nMore.")

    assert _links(runtime) == [(2, 1, False)]


def test_the_claims_of_a_link_that_followed_its_passage_are_not_touched(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    events = started.history(OTHER)

    started.replace_source(notes, MOVED)

    assert started.history(OTHER) == events
    assert started.state(OTHER) == "unchecked"


# ---------------------------------------------------------------- a file as a whole


def test_a_link_to_a_whole_file_goes_stale_when_the_file_is_replaced(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime, article())
    photo = started.add_source("whiteboard-photo.png", b"\x89PNG\r\n")
    started.attach(**passage(photo, None, note="The pass rate written on the board."))
    assert started.state() == "evidence_linked"

    started.replace_source(photo, b"\x89PNG\r\nnew", name="whiteboard-photo.png")

    found = started.claim()
    assert (found["state"], found["reason"]) == ("needs_rechecking", PASSAGE_CHANGED)
    assert [link["stale"] for link in found["evidence"]] == [True]
    assert started.history()[-1][1] == (
        "whiteboard-photo.png was replaced and the linked passage changed."
    )


def test_a_file_that_is_read_for_the_first_time_does_not_make_its_own_links_stale(
    writer: Browser, runtime: Runtime
) -> None:
    started = Article(writer, runtime, article())
    waiting = uploaded(writer, started.project_id, "eval-run-notes.md", NOTES.encode())
    started.attach(**passage(waiting, None, note="Notes I have not seen read yet."))

    read_sources(runtime)

    assert [link["stale"] for link in started.claim()["evidence"]] == [False]
    assert started.state() == "evidence_linked"


# ---------------------------------------------------------------- when reading is out of step


def test_a_revision_that_is_no_longer_current_when_it_is_read_changes_nothing(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    assert (
        replace(writer, started.project_id, notes["id"], "eval-run-notes.md", NINE).status_code
        == 201
    )
    assert (
        replace(writer, started.project_id, notes["id"], "eval-run-notes.md", MOVED).status_code
        == 201
    )

    read_sources(runtime)

    assert _links(runtime) == [(3, 2, False)]
    assert started.state() == "evidence_linked"


def test_a_replacement_that_has_no_text_leaves_no_passage_to_stand_on(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)

    started.replace_source(notes, b"   \n")

    assert _links(runtime) == [(1, 1, True)]
    assert started.state() == "needs_rechecking"


def test_nothing_is_queued_for_a_model(writer: Browser, runtime: Runtime) -> None:
    started, notes = _linked(writer, runtime)

    started.replace_source(notes, NINE)
    writer.patch(f"/projects/{started.project_id}/sources/{notes['id']}", json={"role": "draft"})

    with runtime.read_transaction() as session:
        kinds = set(session.scalars(select(Job.kind)))
    assert kinds == {"extract_source"}


# ---------------------------------------------------------------- a source that goes


def test_deleting_the_source_removes_its_links_and_asks_for_a_recheck(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)

    response = writer.delete(f"/projects/{started.project_id}/sources/{notes['id']}")

    assert response.status_code == 204
    found = started.claim()
    assert (found["state"], found["reason"], found["evidence"]) == (
        "needs_rechecking",
        SOURCE_GONE,
        [],
    )
    assert started.history()[-1][0] == "source_changed"
    assert "eval-run-notes.md" in started.history()[-1][1]
    assert _links(runtime) == []


def test_deleting_the_source_reopens_a_resolved_claim(writer: Browser, runtime: Runtime) -> None:
    started, notes = _linked(writer, runtime)
    started.check(CheckOutcome.CONTRADICTED)
    started.resolve(reason="source_wrong")

    writer.delete(f"/projects/{started.project_id}/sources/{notes['id']}")

    assert (started.state(), started.claim()["resolution"]) == ("needs_rechecking", None)
    assert [kind for kind, _ in started.history()[-2:]] == ["source_changed", "reopened"]


def test_deleting_a_source_that_nothing_links_to_changes_no_claim(
    writer: Browser, runtime: Runtime
) -> None:
    started, _ = _linked(writer, runtime)
    unused = started.add_source("retrieval-results.csv", b"suite,passed\nv2,6\n")
    events = started.history()

    assert (
        writer.delete(f"/projects/{started.project_id}/sources/{unused['id']}").status_code == 204
    )

    assert (started.state(), started.history()) == ("evidence_linked", events)


def test_deleting_one_source_leaves_the_links_to_another(writer: Browser, runtime: Runtime) -> None:
    started, notes = _linked(writer, runtime)
    results = started.add_source("retrieval-results.csv", b"suite,passed\nv2,6\n")
    started.attach(**passage(results, 1))

    writer.delete(f"/projects/{started.project_id}/sources/{notes['id']}")

    assert [link["source"]["name"] for link in started.claim()["evidence"]] == [
        "retrieval-results.csv"
    ]


def test_making_the_source_a_draft_keeps_its_links_as_stale_ones(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)

    response = writer.patch(
        f"/projects/{started.project_id}/sources/{notes['id']}", json={"role": "draft"}
    )

    assert response.status_code == 200
    found = started.claim()
    assert (found["state"], found["reason"]) == ("needs_rechecking", SOURCE_GONE)
    assert [link["stale"] for link in found["evidence"]] == [True]
    assert started.history()[-1][0] == "source_changed"
    assert "is now a draft" in started.history()[-1][1]


def test_making_a_draft_a_source_again_brings_the_links_and_the_judgement_back(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    url = f"/projects/{started.project_id}/sources/{notes['id']}"
    writer.patch(url, json={"role": "draft"})

    writer.patch(url, json={"role": "source"})

    found = started.claim()
    assert (found["state"], found["reason"]) == (
        "evidence_linked",
        "The passage gives the same count.",
    )
    assert [link["stale"] for link in found["evidence"]] == [False]
    assert started.history()[-1] == (
        "source_changed",
        "eval-run-notes.md is a source again, so the linked passage counts as evidence.",
    )


def test_a_contradicted_claim_is_contradicted_again_when_its_draft_is_a_source_again(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    started.check(CheckOutcome.CONTRADICTED, reason="The passage gives another count.")
    url = f"/projects/{started.project_id}/sources/{notes['id']}"
    writer.patch(url, json={"role": "draft"})

    writer.patch(url, json={"role": "source"})

    assert (started.state(), started.claim()["reason"]) == (
        "contradicted",
        "The passage gives another count.",
    )


def test_a_resolution_outlasts_a_round_trip_through_draft(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    started.check(CheckOutcome.CONTRADICTED)
    assert started.resolve(reason="source_wrong", note="Typo in the notes.").status_code == 200
    url = f"/projects/{started.project_id}/sources/{notes['id']}"

    writer.patch(url, json={"role": "draft"})
    during = started.claim()
    writer.patch(url, json={"role": "source"})

    assert (during["state"], during["resolution"]["reason"]) == ("resolved", "source_wrong")
    assert [link["stale"] for link in during["evidence"]] == [True]
    found = started.claim()
    assert (found["state"], found["resolution"]["note"]) == ("resolved", "Typo in the notes.")
    assert [link["stale"] for link in found["evidence"]] == [False]


def test_a_claim_changed_while_its_source_was_a_draft_waits_for_a_check_when_it_is_back(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    url = f"/projects/{started.project_id}/sources/{notes['id']}"
    writer.patch(url, json={"role": "draft"})
    started.save(article("9 of 10 tests passed"))

    writer.patch(url, json={"role": "source"})

    assert started.state() == "needs_rechecking"
    assert [link["stale"] for link in started.claim()["evidence"]] == [False]


def test_a_draft_that_was_replaced_stays_a_draft_and_its_links_stay_stale(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    url = f"/projects/{started.project_id}/sources/{notes['id']}"
    writer.patch(url, json={"role": "draft"})

    started.replace_source(notes, NOTES.encode())

    assert [link["stale"] for link in started.claim()["evidence"]] == [True]
    assert started.state() == "needs_rechecking"


def test_a_draft_that_was_replaced_with_other_text_brings_no_link_back_as_a_source(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    url = f"/projects/{started.project_id}/sources/{notes['id']}"
    writer.patch(url, json={"role": "draft"})
    started.replace_source(notes, NINE)

    writer.patch(url, json={"role": "source"})

    assert [link["stale"] for link in started.claim()["evidence"]] == [True]
    assert started.state() == "needs_rechecking"


# ---------------------------------------------------------------- a passage that comes back


def test_the_original_file_put_back_after_a_wrong_one_brings_the_link_and_the_claim_back(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    started.replace_source(notes, NINE)
    assert started.state() == "needs_rechecking"

    started.replace_source(notes, NOTES.encode())

    found = started.claim()
    assert (found["state"], found["reason"]) == (
        "evidence_linked",
        "The passage gives the same count.",
    )
    assert [(link["stale"], link["source_revision_ordinal"]) for link in found["evidence"]] == [
        (False, 3)
    ]
    assert started.history()[-1] == (
        "source_changed",
        "eval-run-notes.md was replaced and the linked passage is there again.",
    )
    assert _links(runtime) == [(3, 1, False)]


def test_a_passage_that_comes_back_in_another_place_is_found_there(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    started.replace_source(notes, NINE)

    started.replace_source(notes, MOVED)

    assert _links(runtime) == [(3, 2, False)]
    assert started.state() == "evidence_linked"


def test_a_contradicted_claim_is_contradicted_again_when_its_passage_comes_back(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    started.check(CheckOutcome.CONTRADICTED, reason="The passage gives another count.")
    started.replace_source(notes, NINE)

    started.replace_source(notes, NOTES.encode())

    assert (started.state(), started.claim()["reason"]) == (
        "contradicted",
        "The passage gives another count.",
    )


def test_a_claim_whose_words_changed_meanwhile_still_waits_for_a_check(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    started.replace_source(notes, NINE)
    started.save(article("9 of 10 tests passed"))

    started.replace_source(notes, NOTES.encode())

    assert started.state() == "needs_rechecking"
    assert [link["stale"] for link in started.claim()["evidence"]] == [False]


def test_a_claim_edited_and_edited_back_meanwhile_still_waits_for_a_check_when_its_passage_returns(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    started.replace_source(notes, NINE)
    started.save(article("9 of 10 tests passed"))
    started.save(article())

    started.replace_source(notes, NOTES.encode())

    assert started.state() == "needs_rechecking"


def test_a_claim_checked_again_while_its_passage_was_gone_keeps_that_check(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    started.replace_source(notes, NINE)
    started.check(CheckOutcome.UNSUPPORTED, reason="The sources give no such figure.")

    started.replace_source(notes, NOTES.encode())

    assert (started.state(), started.claim()["reason"]) == (
        "unsupported",
        "The sources give no such figure.",
    )


def test_a_resolution_cleared_by_a_replaced_source_does_not_come_back_with_the_passage(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    started.check(CheckOutcome.CONTRADICTED)
    assert started.resolve(reason="source_wrong").status_code == 200
    started.replace_source(notes, NINE)

    started.replace_source(notes, NOTES.encode())

    found = started.claim()
    assert (found["state"], found["resolution"]) == ("needs_rechecking", None)
    assert [link["stale"] for link in found["evidence"]] == [False]


def test_a_claim_with_a_link_still_stale_waits_until_every_link_is_back(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    results = started.add_source("retrieval-results.csv", b"suite,passed\nv2,6\n")
    started.attach(**passage(results, 1))
    started.check(CheckOutcome.EVIDENCE_LINKED, reason="The passage gives the same count.")
    started.replace_source(notes, NINE)
    started.replace_source(results, b"suite,passed\nv2,9\n", name="retrieval-results.csv")

    started.replace_source(notes, NOTES.encode())
    assert started.state() == "needs_rechecking"

    started.replace_source(results, b"suite,passed\nv2,6\n", name="retrieval-results.csv")
    assert started.state() == "evidence_linked"


def test_a_link_to_a_whole_file_never_comes_back(writer: Browser, runtime: Runtime) -> None:
    started = Article(writer, runtime, two_claims())
    scan = started.add_source("scan.png", b"\x89PNG")
    started.attach(**scan_link(scan))
    started.replace_source(scan, b"\x89PNG2", name="scan.png")

    started.replace_source(scan, b"\x89PNG", name="scan.png")

    assert [link["stale"] for link in started.claim()["evidence"]] == [True]


def scan_link(found: dict[str, Any]) -> dict[str, Any]:
    return passage(found, None, note="A photo of the whiteboard")


def test_renaming_a_source_or_keeping_its_role_changes_no_claim(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    url = f"/projects/{started.project_id}/sources/{notes['id']}"
    events = started.history()

    writer.patch(url, json={"name": "run-notes.md", "role": "source"})

    assert (started.state(), started.history()) == ("evidence_linked", events)


# ---------------------------------------------------------------- whose claims


def test_only_the_claims_resting_on_the_changed_source_are_touched(
    writer: Browser, runtime: Runtime
) -> None:
    started, notes = _linked(writer, runtime)
    results = started.add_source("retrieval-results.csv", b"suite,passed\nv2,6\n")
    started.attach(OTHER, **passage(results, 1))
    started.check(CheckOutcome.EVIDENCE_LINKED, claim_id=OTHER)

    started.replace_source(notes, NINE)

    assert (started.state(CLAIM), started.state(OTHER)) == ("needs_rechecking", "evidence_linked")
    assert started.claim(OTHER)["evidence"][0]["stale"] is False


def test_the_claims_of_other_projects_are_not_touched(writer: Browser, runtime: Runtime) -> None:
    started, notes = _linked(writer, runtime)
    other = Article(writer, runtime, article(claim_id="claim00003"))
    other_notes = other.add_source()
    other.attach("claim00003", **passage(other_notes, 1))
    other.check(CheckOutcome.EVIDENCE_LINKED, claim_id="claim00003")

    started.replace_source(notes, NINE)

    assert other.state("claim00003") == "evidence_linked"
