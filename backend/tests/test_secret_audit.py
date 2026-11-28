"""A whole generation with secrets in it: nothing stored anywhere may hold one.

The sweep reads every row of every table and every blob on disk, rather than the
places a secret is expected: a leak is by definition somewhere nobody looked.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select

from groundscribe.db import Base, TransactionFactory
from groundscribe.llm.fake import InjectableFailure
from groundscribe.llm.generation import GenerationFailed
from groundscribe.provenance.redaction import Redactor
from llm_helpers import INVALID_ENUM, TEMPLATE, VALID, Assessment, Harness, build_harness

CONNECTION_KEY = "local-endpoint-key-with-no-recognisable-shape"
PASTED_KEY = "sk-live-0123456789abcdefghij"
SECRETS = (CONNECTION_KEY, PASTED_KEY)


@pytest.fixture
async def leaked(transaction: TransactionFactory, tmp_path: Path) -> Harness:
    """A repaired generation and a refused one, each fed and echoing both secrets."""
    harness = build_harness(transaction, tmp_path, redactor=Redactor(secrets=[CONNECTION_KEY]))
    variables = {"claim": f"The deploy key is {PASTED_KEY}."}

    harness.client.script_failure(TEMPLATE, InjectableFailure.PROVIDER_ERROR)
    harness.client.script_text(TEMPLATE, f"I was sent {CONNECTION_KEY} and {PASTED_KEY}")
    harness.client.script_response(TEMPLATE, INVALID_ENUM | {"reason": f"saw {PASTED_KEY}"})
    harness.client.script_response(TEMPLATE, VALID | {"reason": f"echo {CONNECTION_KEY}"})
    await harness.generator.generate(
        harness.operation,
        harness.target(),
        template_id=TEMPLATE,
        variables=variables,
        schema=Assessment,
    )

    harness.client.script_refusal(TEMPLATE, f"refusing to repeat {CONNECTION_KEY}")
    with pytest.raises(GenerationFailed) as failure:
        await harness.generator.generate_text(
            harness.operation, harness.target(), template_id=TEMPLATE, variables=variables
        )
    harness.recorder.fail_operation(harness.operation, error=str(failure.value))
    return harness


def _every_stored_value(harness: Harness) -> list[str]:
    with harness.transaction() as session:
        return [
            repr(row)
            for table in Base.metadata.sorted_tables
            for row in session.execute(select(table)).all()
        ]


def test_no_database_row_holds_a_secret(leaked: Harness) -> None:
    rows = _every_stored_value(leaked)

    assert len(rows) > 10
    for secret in SECRETS:
        assert not [row for row in rows if secret in row]


def test_no_blob_on_disk_holds_a_secret(leaked: Harness, tmp_path: Path) -> None:
    blobs = [
        path.read_text(encoding="utf-8")
        for path in (tmp_path / "blobs").rglob("*")
        if path.is_file()
    ]

    assert len(blobs) > 5
    for secret in SECRETS:
        assert not [blob for blob in blobs if secret in blob]


def test_the_live_request_still_carried_what_the_model_needed(leaked: Harness) -> None:
    """Redaction is a storage rule: the model was sent the text as written."""
    assert PASTED_KEY in leaked.client.received_requests[0].user_text()


def test_the_records_are_all_still_there(leaked: Harness) -> None:
    invocations = leaked.invocations()
    prompts = [leaked.snapshot(call.request_snapshot_id)["rendered_prompt"] for call in invocations]
    replies = [
        leaked.snapshot(call.raw_response_snapshot_id)
        for call in invocations
        if call.raw_response_snapshot_id is not None
    ]

    assert len(invocations) == 5
    assert "Assess this claim: The deploy key is [REDACTED:api_key]" in prompts
    assert "I was sent [REDACTED:secret] and [REDACTED:api_key]" in replies
