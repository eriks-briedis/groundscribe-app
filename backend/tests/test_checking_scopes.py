"""Which claims each scope of a check judges, as a table."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from groundscribe.checking.request import CheckRequest, CheckScope
from groundscribe.checking.snapshot import ClaimView
from groundscribe.claims.enums import ClaimState

CHECKED = datetime(2026, 3, 4, 12, 0, tzinfo=UTC)
EARLIER = CHECKED - timedelta(hours=1)
LATER = CHECKED + timedelta(hours=1)


def _claim(
    state: ClaimState,
    *,
    checked_at: datetime | None = CHECKED,
    text_hash: str = "words",
    checked_text_hash: str | None = "words",
    linked_at: datetime | None = None,
    claim_id: str = "claim00001",
) -> ClaimView:
    return ClaimView(
        claim_id,
        "Six of ten tests passed",
        text_hash,
        state,
        (),
        checked_at=checked_at,
        checked_text_hash=checked_text_hash,
        linked_at=linked_at,
    )


UNCHECKED = ClaimState.UNCHECKED
UNSUPPORTED = ClaimState.UNSUPPORTED

#: (what the claim is like, when the newest source text was read, whether `open` judges it)
OPEN_CASES = [
    pytest.param(_claim(ClaimState.NEEDS_RECHECKING), None, True, id="out of date"),
    pytest.param(
        _claim(ClaimState.NEEDS_RECHECKING), EARLIER, True, id="out of date, no new source"
    ),
    pytest.param(
        _claim(UNCHECKED, checked_at=None, checked_text_hash=None),
        None,
        True,
        id="never checked",
    ),
    pytest.param(
        _claim(UNCHECKED, checked_at=None, checked_text_hash=None),
        EARLIER,
        True,
        id="never checked, with a source",
    ),
    pytest.param(_claim(UNCHECKED), None, False, id="read as not factual, nothing changed"),
    pytest.param(_claim(UNCHECKED), EARLIER, False, id="read as not factual, source is older"),
    pytest.param(
        _claim(UNCHECKED), CHECKED, False, id="read as not factual, source at that moment"
    ),
    pytest.param(_claim(UNCHECKED), LATER, True, id="read as not factual, a source came after"),
    pytest.param(
        _claim(UNCHECKED, text_hash="new words"),
        None,
        True,
        id="read as not factual, words changed",
    ),
    pytest.param(
        _claim(UNCHECKED, linked_at=LATER), None, True, id="read as not factual, linked since"
    ),
    pytest.param(
        _claim(UNCHECKED, linked_at=EARLIER), None, False, id="read as not factual, linked before"
    ),
    pytest.param(_claim(UNSUPPORTED), None, False, id="unsupported, nothing changed"),
    pytest.param(_claim(UNSUPPORTED), EARLIER, False, id="unsupported, source is older"),
    pytest.param(_claim(UNSUPPORTED), LATER, True, id="unsupported, a source came after"),
    pytest.param(
        _claim(UNSUPPORTED, text_hash="new words"), None, True, id="unsupported, words changed"
    ),
    pytest.param(_claim(UNSUPPORTED, linked_at=LATER), None, True, id="unsupported, linked since"),
    pytest.param(_claim(ClaimState.EVIDENCE_LINKED), LATER, False, id="supported"),
    pytest.param(_claim(ClaimState.CONTRADICTED), LATER, False, id="contradicted"),
    pytest.param(_claim(ClaimState.RESOLVED), LATER, False, id="resolved"),
]


@pytest.mark.parametrize(("claim", "sources_ready_at", "judged"), OPEN_CASES)
def test_an_open_check_judges_a_claim_only_when_something_may_have_changed_the_answer(
    claim: ClaimView, sources_ready_at: datetime | None, judged: bool
) -> None:
    assert CheckRequest(CheckScope.OPEN).judges(claim, sources_ready_at) is judged


@pytest.mark.parametrize("state", list(ClaimState))
def test_a_full_check_judges_every_claim_but_a_resolved_one(state: ClaimState) -> None:
    claim = _claim(state)

    assert CheckRequest(CheckScope.ALL).judges(claim, LATER) is (state is not ClaimState.RESOLVED)


@pytest.mark.parametrize("state", list(ClaimState))
def test_a_check_of_named_claims_judges_exactly_those_whatever_state_they_are_in(
    state: ClaimState,
) -> None:
    request = CheckRequest(CheckScope.CLAIMS, ("claim00001",))

    assert request.judges(_claim(state), None) is True
    assert request.judges(_claim(state, claim_id="claim00002"), None) is False
