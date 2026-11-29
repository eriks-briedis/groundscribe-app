"""Finding passages: BM25 over words, and which sources are searched."""

from __future__ import annotations

import math
import random
import re
from collections import Counter
from typing import Any

import pytest

from account_helpers import Browser, SteppedClock
from groundscribe.app.runtime import Runtime
from groundscribe.sources import search as searching
from groundscribe.sources.search import K1, B, Bm25Index, SegmentText, rank
from project_helpers import create_project
from source_helpers import pasted, read_sources, replace, uploaded


def _segments(*texts: str, source: str = "s1") -> list[SegmentText]:
    return [SegmentText(source, ordinal, text) for ordinal, text in enumerate(texts)]


def _order(query: str, *texts: str) -> list[int]:
    return [hit.segment.ordinal for hit in rank(query, _segments(*texts))]


# ---------------------------------------------------------------- the ranking


def _ranked_the_slow_way(query: str, segments: list[SegmentText]) -> list[tuple[int, float]]:
    """BM25 as it was first written: every passage counted again for every query."""
    words = re.compile(r"\w+")
    corpus = [(segment, Counter(words.findall(segment.text.lower()))) for segment in segments]
    terms = sorted(set(words.findall(query.lower())))
    containing = {term: sum(term in counts for _, counts in corpus) for term in terms}
    average = sum(sum(counts.values()) for _, counts in corpus) / max(len(corpus), 1)
    found = []
    for segment, counts in corpus:
        length = sum(counts.values())
        score = sum(
            math.log(1 + (len(corpus) - containing[term] + 0.5) / (containing[term] + 0.5))
            * counts[term]
            * (K1 + 1)
            / (counts[term] + K1 * (1 - B + B * length / average))
            for term in terms
            if counts[term]
        )
        if score:
            found.append((segment, score))
    found.sort(key=lambda hit: (-hit[1], hit[0].source_id, hit[0].ordinal))
    return [(segment.ordinal, score) for segment, score in found]


def test_an_index_ranks_every_query_exactly_as_ranking_the_passages_afresh_does() -> None:
    vocabulary = ["tests", "passed", "6", "10", "reranker", "latency", "index", "Q3", "run", "of"]
    rng = random.Random(3)
    corpus = [
        SegmentText(
            f"s{rng.randint(1, 3)}", ordinal, " ".join(rng.choices(vocabulary, k=ordinal % 9))
        )
        for ordinal in range(60)
    ]
    index = Bm25Index(corpus)

    for _ in range(40):
        query = " ".join(rng.choices([*vocabulary, "absent"], k=rng.randint(1, 4)))
        expected = _ranked_the_slow_way(query, corpus)
        for found in (index.rank(query), rank(query, corpus)):
            assert [hit.segment.ordinal for hit in found] == [o for o, _ in expected]
            assert [hit.score for hit in found] == pytest.approx([score for _, score in expected])
        assert [hit.segment.ordinal for hit in index.rank(query, limit=5)] == [
            o for o, _ in expected[:5]
        ]


def test_the_words_of_the_passages_are_counted_once_however_many_queries_are_asked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    counted: list[str] = []
    real = searching._words

    def counting(text: str) -> list[str]:
        counted.append(text)
        return real(text)

    monkeypatch.setattr(searching, "_words", counting)
    index = Bm25Index(_segments("alpha beta", "beta gamma", "gamma delta"))

    for query in ("alpha", "beta", "gamma", "delta"):
        index.rank(query)

    assert len(counted) == 3 + 4


def test_the_score_is_bm25_with_the_usual_constants() -> None:
    assert (K1, B) == (1.5, 0.75)
    corpus = _segments("alpha beta", "beta gamma")

    (hit,) = rank("alpha", corpus)

    # idf = ln(1 + (2 - 1 + 0.5) / (1 + 0.5)); a segment of average length, term seen once.
    assert hit.score == pytest.approx(math.log(2) * (1 * 2.5) / (1 + 1.5))
    assert hit.segment == corpus[0]


def test_a_segment_that_holds_the_word_more_often_ranks_higher() -> None:
    assert _order("tests", "tests passed", "tests tests passed", "nothing here") == [1, 0]


def test_a_rare_word_counts_for_more_than_a_common_one() -> None:
    texts = ("reranker was on", "the run was long", "the suite was long", "the index was old")

    assert _order("reranker the", *texts)[0] == 0


def test_a_long_segment_is_not_favoured_over_a_short_one_with_the_same_words() -> None:
    long = "tests " + "filler " * 200

    assert _order("tests", long, "tests passed", "other words") == [1, 0]


def test_a_long_segment_that_repeats_the_word_still_beats_a_short_one_that_does_not_have_it() -> (
    None
):
    assert _order("tests", "x " * 50 + "tests tests tests", "no match here") == [0]


def test_numbers_are_words_and_match_whole() -> None:
    texts = ("6 of 10 tests passed", "16 of 100 files", "ten of ten")

    assert _order("6", *texts) == [0]
    assert _order("10", *texts) == [0]
    assert _order("6 10", *texts) == [0]


def test_case_and_script_do_not_matter() -> None:
    assert _order("RÉSULTATS", "Résultats: 6 of 10", "other") == [0]
    assert _order("Результаты", "результаты прогона", "other") == [0]


def test_punctuation_separates_words() -> None:
    assert _order("retrieval", "Suite: retrieval-v2.", "v3 only") == [0]
    assert _order("v2", "Suite: retrieval-v2.", "v3 only") == [0]


def test_a_word_repeated_in_the_query_counts_once() -> None:
    texts = ("tests passed", "other words")

    assert (
        rank("tests", _segments(*texts))[0].score == rank("tests tests", _segments(*texts))[0].score
    )


@pytest.mark.parametrize("query", ["", "   ", "...", "-- !!"])
def test_a_query_with_no_words_finds_nothing(query: str) -> None:
    assert rank(query, _segments("tests passed")) == []


def test_a_query_no_segment_has_a_word_of_finds_nothing() -> None:
    assert rank("reranker", _segments("tests passed", "index was old")) == []
    assert rank("tests", []) == []


def test_segments_without_a_word_of_the_query_are_not_returned() -> None:
    assert sorted(_order("old index", "the old run", "tests passed", "the index")) == [0, 2]


def test_equal_scores_go_to_the_lower_source_and_then_the_earlier_segment() -> None:
    corpus = [
        SegmentText("b", 0, "tests passed"),
        SegmentText("a", 1, "tests passed"),
        SegmentText("a", 0, "tests passed"),
    ]

    assert [(h.segment.source_id, h.segment.ordinal) for h in rank("tests", corpus)] == [
        ("a", 0),
        ("a", 1),
        ("b", 0),
    ]


def test_the_best_hit_comes_first() -> None:
    hits = rank("tests", _segments("a tests b c d e", "tests", "tests tests x"))

    assert [hit.score for hit in hits] == sorted((hit.score for hit in hits), reverse=True)


def test_ranking_takes_any_iterable_once() -> None:
    assert [h.segment.ordinal for h in rank("tests", iter(_segments("tests", "none")))] == [0]


# ---------------------------------------------------------------- what is searched

SEARCH = "/projects/{}/sources/search"


def _search(browser: Browser, project_id: str, query: str, **params: int) -> list[dict[str, Any]]:
    response = browser.get(SEARCH.format(project_id), params={"q": query, **params})
    assert response.status_code == 200, response.text
    return list(response.json())


def _names(hits: list[dict[str, Any]]) -> set[str]:
    return {hit["source"]["name"] for hit in hits}


def test_a_hit_says_which_source_which_revision_and_which_passage(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    added = uploaded(
        writer,
        project["id"],
        "eval-run-notes.md",
        b"# Run\n\nSuite: retrieval-v2. 6 of 10 passed.\n",
    )
    read_sources(runtime)

    (hit,) = _search(writer, project["id"], "6 of 10")

    assert set(hit) == {"source", "revision_ordinal", "segment", "score"}
    assert hit["source"] == {"id": added["id"], "name": "eval-run-notes.md"}
    assert hit["revision_ordinal"] == 1
    assert hit["segment"] == {
        "ordinal": 1,
        "kind": "paragraph",
        "text": "Suite: retrieval-v2. 6 of 10 passed.",
        "locator": {"line_start": 3, "line_end": 3},
        "char_start": 7,
        "char_end": 43,
    }
    assert isinstance(hit["score"], float) and hit["score"] > 0


def test_passages_are_found_across_sources_and_by_their_numbers(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    uploaded(writer, project["id"], "eval-run-notes.md", b"Suite: retrieval-v2. 6 of 10 passed.\n")
    uploaded(writer, project["id"], "retrieval-results.csv", b"test,passed\nQ1,6\nQ2,10\n")
    pasted(writer, project["id"], "Call notes", "Nothing about the run.")
    read_sources(runtime)

    hits = _search(writer, project["id"], "10")

    assert _names(hits) == {"eval-run-notes.md", "retrieval-results.csv"}
    (row,) = [hit["segment"] for hit in hits if hit["source"]["name"] == "retrieval-results.csv"]
    assert (row["text"], row["locator"]) == ("Q2,10", {"row": 2, "columns": ["test", "passed"]})


def test_only_the_current_ready_revision_of_a_source_that_is_evidence_is_searched(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    project = create_project(writer)
    pid = project["id"]
    uploaded(writer, pid, "evidence.md", b"The run used reranker alpha.\n")
    uploaded(writer, pid, "old-draft.docx", b"x", role="draft")
    pasted(writer, pid, "My draft", "The reranker draft said alpha.", role="draft")
    uploaded(writer, pid, "photo.png", b"alpha")
    replaced = uploaded(writer, pid, "notes.md", b"The earlier text said reranker beta.\n")
    read_sources(runtime)
    replace(writer, pid, replaced["id"], "notes.md", b"The later text says gamma.\n")
    read_sources(runtime)
    uploaded(writer, pid, "pending.md", b"Still waiting: reranker.\n")

    assert _names(_search(writer, pid, "reranker")) == {"evidence.md"}
    assert [hit["revision_ordinal"] for hit in _search(writer, pid, "gamma")] == [2]
    assert _search(writer, pid, "beta") == []


def test_a_source_changed_to_a_draft_is_no_longer_found_and_back_again_is(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", b"Reranker was on.\n")
    read_sources(runtime)
    url = f"/projects/{project['id']}/sources/{added['id']}"

    writer.patch(url, json={"role": "draft"})
    as_draft = _search(writer, project["id"], "reranker")
    writer.patch(url, json={"role": "source"})

    assert as_draft == []
    assert len(_search(writer, project["id"], "reranker")) == 1


def test_a_search_covers_one_project_only(writer: Browser, runtime: Runtime) -> None:
    mine = create_project(writer)
    other = create_project(writer)
    uploaded(writer, mine["id"], "eval-run-notes.md", b"Reranker was on.\n")
    uploaded(writer, other["id"], "other-notes.md", b"Reranker was off.\n")
    read_sources(runtime)

    assert _names(_search(writer, mine["id"], "reranker")) == {"eval-run-notes.md"}


def test_the_limit_is_ten_by_default_and_at_most_fifty(writer: Browser, runtime: Runtime) -> None:
    project = create_project(writer)
    text = "".join(f"Tests passed in run {n}.\n\n" for n in range(60))
    uploaded(writer, project["id"], "eval-run-notes.md", text.encode())
    read_sources(runtime)

    assert len(_search(writer, project["id"], "tests")) == 10
    assert len(_search(writer, project["id"], "tests", limit=3)) == 3
    assert len(_search(writer, project["id"], "tests", limit=50)) == 50
    for limit in (0, 51):
        response = writer.get(SEARCH.format(project["id"]), params={"q": "tests", "limit": limit})
        assert response.status_code == 422


@pytest.mark.parametrize("query", ["", "x" * 201])
def test_a_query_is_one_to_two_hundred_characters(writer: Browser, query: str) -> None:
    project = create_project(writer)

    assert writer.get(SEARCH.format(project["id"]), params={"q": query}).status_code == 422


def test_a_query_with_no_match_gets_an_empty_list(writer: Browser, runtime: Runtime) -> None:
    project = create_project(writer)
    uploaded(writer, project["id"], "eval-run-notes.md", b"Reranker was on.\n")
    read_sources(runtime)

    assert _search(writer, project["id"], "chunk overlap") == []
    assert _search(writer, project["id"], "!!!") == []
    assert _search(writer, create_project(writer)["id"], "reranker") == []
