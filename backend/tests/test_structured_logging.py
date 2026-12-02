"""Structured logs: correlated by id, and redacted before any handler sees them."""

from __future__ import annotations

import io
import json
import logging

import pytest

from account_helpers import add_article, add_project, add_user
from groundscribe.db import TransactionFactory
from groundscribe.jobs.queue import JobQueue
from groundscribe.jobs.worker import JobContext, JobOutcome, Worker
from groundscribe.observability.logging import (
    CORRELATION_FIELDS,
    LOGGER_ROOT,
    Correlation,
    EventLogger,
    JSONFormatter,
    configure_logging,
    event_logger,
)
from groundscribe.provenance.redaction import Redactor
from log_helpers import Captured

SECRET = "sk-live-0123456789abcdefghij"


@pytest.fixture
def log() -> EventLogger:
    return event_logger(f"{LOGGER_ROOT}.tests")


def test_the_correlation_vocabulary_is_fixed() -> None:
    assert CORRELATION_FIELDS == (
        "user_id",
        "project_id",
        "article_id",
        "operation_id",
        "job_id",
        "model_invocation_id",
    )


def test_a_line_carries_every_correlation_id_it_was_given(
    log: EventLogger, captured: Captured
) -> None:
    ids = {field: f"{field}-1" for field in CORRELATION_FIELDS}

    log.info("model.invoked", Correlation(**ids), attempt=2)

    (line,) = captured.lines()
    assert line["event"] == "model.invoked"
    assert line["level"] == "INFO"
    assert line["logger"] == f"{LOGGER_ROOT}.tests"
    assert line["attempt"] == 2
    assert {field: line[field] for field in CORRELATION_FIELDS} == ids
    assert line["timestamp"].endswith("+00:00")


def test_an_id_nobody_knows_is_absent_rather_than_null(
    log: EventLogger, captured: Captured
) -> None:
    log.warning("job.claimed", Correlation(job_id="j1"))
    log.info("no correlation at all")

    first, second = captured.lines()
    assert first["job_id"] == "j1"
    assert "operation_id" not in first
    assert not set(CORRELATION_FIELDS) & set(second)


def test_a_secret_in_a_field_never_reaches_a_handler(log: EventLogger, captured: Captured) -> None:
    log.info("call.failed", detail=f"provider echoed {SECRET}", api_key="plain-looking")

    assert SECRET not in captured.received()
    assert "plain-looking" not in captured.received()
    (line,) = captured.lines()
    assert line["api_key"] == "[REDACTED:api_key]"


def test_a_secret_in_the_event_message_never_reaches_a_handler(
    log: EventLogger, captured: Captured
) -> None:
    log.info(f"connection test failed for key {SECRET}")

    assert SECRET not in captured.received()
    assert "connection test failed" in captured.lines()[0]["event"]


def test_a_secret_in_a_traceback_never_reaches_a_handler(
    log: EventLogger, captured: Captured
) -> None:
    try:
        raise RuntimeError(f"401 Unauthorized: Bearer {SECRET}")
    except RuntimeError as exc:
        log.error("call.failed", Correlation(job_id="j1"), exception=exc)

    assert SECRET not in captured.received()
    assert captured.records[0].exc_info is None
    (line,) = captured.lines()
    assert "RuntimeError: 401 Unauthorized" in line["traceback"]
    assert "Traceback (most recent call last)" in line["traceback"]


def test_a_registered_literal_is_redacted_everywhere(captured: Captured) -> None:
    log = event_logger(f"{LOGGER_ROOT}.tests", redactor=Redactor(secrets=["hunter two"]))

    try:
        raise ValueError("bad passphrase hunter two")
    except ValueError as exc:
        log.error("sign-in with hunter two failed", exception=exc, note="hunter two")

    assert "hunter two" not in captured.received()


def test_lines_written_through_a_plain_logger_are_redacted_by_the_formatter() -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JSONFormatter())
    logger = logging.getLogger(f"{LOGGER_ROOT}.tests.plain")
    logger.addHandler(handler)
    logger.propagate = False

    try:
        raise RuntimeError(f"upstream said {SECRET}")
    except RuntimeError:
        logger.exception("request with %s failed", SECRET)
    logger.removeHandler(handler)

    line = json.loads(stream.getvalue())
    assert SECRET not in stream.getvalue()
    assert "RuntimeError" in line["traceback"]
    assert line["event"].startswith("request with")


@pytest.mark.parametrize("field", ["job_id", "timestamp", "logger", "traceback"])
def test_a_field_may_not_take_a_reserved_name(log: EventLogger, field: str) -> None:
    with pytest.raises(ValueError, match=field):
        log.info("anything", None, **{field: "forged"})


def test_configuring_logging_twice_does_not_double_every_line() -> None:
    logger = logging.getLogger(LOGGER_ROOT)
    before = list(logger.handlers)
    stream = io.StringIO()

    configure_logging(stream=stream)
    configure_logging(stream=stream)
    event_logger(f"{LOGGER_ROOT}.tests").info("once")
    added = [handler for handler in logger.handlers if handler not in before]
    for handler in added:
        logger.removeHandler(handler)

    assert len(added) <= 1
    assert stream.getvalue().count('"event": "once"') == len(added)
    assert logger.propagate is False


async def test_the_worker_logs_a_job_with_the_ids_behind_it(
    transaction: TransactionFactory, captured: Captured
) -> None:
    async def explode(_context: JobContext) -> JobOutcome:
        raise RuntimeError(f"endpoint rejected {SECRET}")

    with transaction() as session:
        add_user(session, "u1")
        add_project(session, "p1", owner_id="u1")
        add_article(session, "a1", project_id="p1")
        job_id = (
            JobQueue(session)
            .enqueue(kind="explode", user_id="u1", project_id="p1", article_id="a1")
            .id
        )

    await Worker(transaction=transaction, handlers={"explode": explode}).run_once()

    claimed, failed = captured.lines()
    assert (claimed["event"], claimed["level"]) == ("job.claimed", "INFO")
    assert (failed["event"], failed["level"]) == ("job.failed", "ERROR")
    assert (failed["job_id"], failed["user_id"], failed["project_id"], failed["article_id"]) == (
        job_id,
        "u1",
        "p1",
        "a1",
    )
    assert failed["kind"] == "explode"
    assert failed["error_type"] == "RuntimeError"
    assert SECRET not in captured.received()


def test_a_secret_inside_a_field_that_is_not_text_never_reaches_a_handler(
    log: EventLogger, captured: Captured
) -> None:
    log.info(
        "call.failed",
        error=RuntimeError(f"401 for Bearer {SECRET}"),
        attempts=(f"first sent {SECRET}", 2),
        seen={f"key {SECRET}"},
        nested={"headers": ({"api_key": "plain-looking"},), 7: f"Bearer {SECRET}"},
    )

    assert SECRET not in captured.received()
    assert "plain-looking" not in captured.received()
    (line,) = captured.lines()
    assert line["error"].startswith("401 for Bearer [REDACTED")
    assert line["attempts"][1] == 2
    assert line["nested"]["headers"] == [{"api_key": "[REDACTED:api_key]"}]
