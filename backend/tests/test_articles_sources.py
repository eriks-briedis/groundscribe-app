"""Articles of one project share its sources: a change to a source reaches every one that rests
on it, and it is told which they are."""

from __future__ import annotations

from typing import Any

from account_helpers import Browser
from claim_helpers import CLAIM, NOTES, OTHER, Article, article, passage
from document_helpers import doc, heading, origin_of, table
from groundscribe.app.runtime import Runtime
from groundscribe.claims.enums import CheckOutcome
from source_helpers import source

NINE = NOTES.replace("6 of 10", "9 of 10").encode()
TABLE_NOTES = b"6 of 10 tests passed.\n\n| test | passed |\n| --- | --- |\n| Q1 | yes |\n"


def _two_articles_on_one_source(
    writer: Browser, runtime: Runtime
) -> tuple[Article, Article, dict[str, Any]]:
    """Two articles of a project, each with a claim linked to the second passage of one source."""
    first = Article(writer, runtime, article())
    second = Article(writer, runtime, article(claim_id=OTHER), beside=first)
    notes = first.add_source()
    for each, claim_id in ((first, CLAIM), (second, OTHER)):
        assert each.attach(claim_id, **passage(notes, 1)).status_code == 201
        each.check(CheckOutcome.EVIDENCE_LINKED, claim_id=claim_id)
    return first, second, notes


def test_replacing_a_source_marks_the_claims_that_rest_on_it_in_every_article(
    writer: Browser, runtime: Runtime
) -> None:
    first, second, notes = _two_articles_on_one_source(writer, runtime)
    assert (first.state(CLAIM), second.state(OTHER)) == ("evidence_linked", "evidence_linked")

    first.replace_source(notes, NINE)

    assert (first.state(CLAIM), second.state(OTHER)) == ("needs_rechecking", "needs_rechecking")
    for each, claim_id in ((first, CLAIM), (second, OTHER)):
        assert each.history(claim_id)[-1] == (
            "source_changed",
            "eval-run-notes.md was replaced and the linked passage changed.",
        )


def test_removing_a_source_marks_the_claims_that_rest_on_it_in_every_article(
    writer: Browser, runtime: Runtime
) -> None:
    first, second, notes = _two_articles_on_one_source(writer, runtime)

    assert writer.delete(f"/projects/{first.project_id}/sources/{notes['id']}").status_code == 204

    for each, claim_id in ((first, CLAIM), (second, OTHER)):
        found = each.claim(claim_id)
        assert (found["state"], found["reason"]) == (
            "needs_rechecking",
            "The linked source is no longer available.",
        )


def test_replacing_a_source_makes_the_linked_tables_of_every_article_out_of_date(
    writer: Browser, runtime: Runtime
) -> None:
    first = Article(writer, runtime)
    second = Article(writer, runtime, beside=first)
    results = first.add_source("results.md", TABLE_NOTES)
    linked = origin_of(results["id"], 1, ["test", "passed"], [1])
    for each in (first, second):
        each.save(
            doc(heading(1, "Results"), table(2, ["Test", "Passed"], ["Q1", "yes"], origin=linked))
        )

    def states() -> list[str]:
        return [
            each.browser.get(f"{each.path}/tables").json()["tables"][0]["state"]
            for each in (first, second)
        ]

    assert states() == ["current", "current"]

    first.replace_source(
        results, TABLE_NOTES.replace(b"| Q1 | yes |", b"| Q1 | flaky |"), "results.md"
    )

    assert states() == ["out_of_date", "out_of_date"]


def test_a_source_says_which_articles_rest_on_it(writer: Browser, runtime: Runtime) -> None:
    first, second, notes = _two_articles_on_one_source(writer, runtime)
    unused = Article(writer, runtime, beside=first)

    detail = source(writer, first.project_id, notes["id"])

    wanted = {first.id, second.id}
    assert {item["id"] for item in detail["used_by"]} == wanted
    assert unused.id not in wanted
    assert {item["title"] for item in detail["used_by"]} == {"Notes on a failed retrieval eval"}


def test_a_source_no_article_rests_on_is_used_by_none(writer: Browser, runtime: Runtime) -> None:
    first = Article(writer, runtime, article())
    notes = first.add_source()

    assert source(writer, first.project_id, notes["id"])["used_by"] == []


def test_a_table_copied_from_a_source_makes_its_article_rest_on_it(
    writer: Browser, runtime: Runtime
) -> None:
    plain = Article(writer, runtime)
    notes = plain.add_source("results.md", TABLE_NOTES)
    linked = origin_of(notes["id"], 1, ["test", "passed"], [1])
    with_table = Article(
        writer,
        runtime,
        doc(heading(1, "Results"), table(2, ["Test", "Passed"], ["Q1", "yes"], origin=linked)),
        beside=plain,
    )

    found = source(writer, plain.project_id, notes["id"])

    assert [item["id"] for item in found["used_by"]] == [with_table.id]


def test_a_claim_that_left_the_text_no_longer_makes_its_article_rest_on_a_source(
    writer: Browser, runtime: Runtime
) -> None:
    first, _second, notes = _two_articles_on_one_source(writer, runtime)
    first.save(doc(heading(1, "Nothing claimed any more")), checkpoint=True)

    found = source(writer, first.project_id, notes["id"])

    assert first.id not in [item["id"] for item in found["used_by"]]


def test_two_articles_of_a_project_both_see_all_its_sources_for_a_claim_to_link(
    writer: Browser, runtime: Runtime
) -> None:
    first = Article(writer, runtime, article())
    second = Article(writer, runtime, article(claim_id=OTHER), beside=first)
    notes = first.add_source()

    candidates = writer.get(f"{second.path}/claims/{OTHER}/candidates").json()

    assert {hit["source"]["id"] for hit in candidates["hits"]} == {notes["id"]}
