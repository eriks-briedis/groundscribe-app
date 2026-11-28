"""The ``groundscribe`` command: worker, contract export, migrations."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import inspect
from typer.testing import CliRunner

from groundscribe.app import bootstrap
from groundscribe.cli import app, main
from groundscribe.db import Base
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.jobs.worker import JobContext, JobOutcome, Worker

runner = CliRunner()


@pytest.fixture(autouse=True)
def installation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A throwaway installation, and no ``.env`` from the developer's checkout."""
    monkeypatch.setenv(bootstrap.DATABASE_URL_ENV, f"sqlite+pysqlite:///{tmp_path / 'app.db'}")
    monkeypatch.setenv(bootstrap.BLOB_ROOT_ENV, str(tmp_path / "blobs"))
    monkeypatch.setenv(bootstrap.KEY_ROOT_ENV, str(tmp_path / "keys"))
    monkeypatch.setattr(main, "load_env_file", lambda: {})
    monkeypatch.setattr(main, "configure_logging", lambda: None)
    bootstrap.engine.cache_clear()
    bootstrap.build_runtime.cache_clear()
    try:
        yield tmp_path
    finally:
        bootstrap.engine().dispose()
        bootstrap.engine.cache_clear()
        bootstrap.build_runtime.cache_clear()


def test_the_command_offers_exactly_three_groups() -> None:
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    for group in ("worker", "contracts", "db"):
        assert group in result.output
    assert {group.name for group in app.registered_groups} == {"worker", "contracts", "db"}


def test_db_upgrade_migrates_the_configured_database() -> None:
    result = runner.invoke(app, ["db", "upgrade"])

    assert result.exit_code == 0, result.output
    tables = set(inspect(bootstrap.engine()).get_table_names())
    assert tables == {*Base.metadata.tables, "alembic_version"}


def test_contracts_export_writes_the_contract(tmp_path: Path) -> None:
    target = tmp_path / "openapi.json"

    result = runner.invoke(app, ["contracts", "export", "--path", str(target)])

    assert result.exit_code == 0, result.output
    assert "/health" in json.loads(target.read_text(encoding="utf-8"))["paths"]


def test_worker_run_once_drains_the_queue_and_exits(monkeypatch: pytest.MonkeyPatch) -> None:
    async def echo(context: JobContext) -> JobOutcome:
        return JobOutcome(result={"kind": context.job.kind})

    monkeypatch.setitem(bootstrap.JOB_HANDLERS, "echo", echo)
    runner.invoke(app, ["db", "upgrade"])
    with bootstrap.build_runtime().transaction() as session:
        job_id = JobQueue(session).enqueue(kind="echo").id

    result = runner.invoke(app, ["worker", "run", "--once", "--worker-id", "cli-worker"])

    assert result.exit_code == 0, result.output
    assert "reclaimed 0 job(s), ran 1 job(s)" in result.output
    with bootstrap.build_runtime().read_transaction() as session:
        job = session.get_one(Job, job_id)
        assert job.status is JobStatus.SUCCEEDED
        assert job.claimed_by == "cli-worker"


def test_worker_run_without_once_runs_the_long_lived_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    polled: list[float] = []

    async def stop_immediately(self: Worker, *, poll_seconds: float) -> None:
        polled.append(poll_seconds)

    monkeypatch.setattr(Worker, "run_forever", stop_immediately)

    result = runner.invoke(app, ["worker", "run", "--poll-seconds", "0.5"])

    assert result.exit_code == 0, result.output
    assert polled == [0.5]


def test_the_console_script_entry_point_runs_the_app(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["groundscribe", "--help"])

    with pytest.raises(SystemExit) as exit_info:
        main.run()

    assert exit_info.value.code == 0
