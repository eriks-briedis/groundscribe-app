"""The ``groundscribe`` command: worker, contract export, migrations, account recovery."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import inspect
from typer.testing import CliRunner

from groundscribe.accounts.directory import UserDirectory
from groundscribe.accounts.enums import Role
from groundscribe.accounts.models import User
from groundscribe.accounts.sessions import SessionStore, authenticate
from groundscribe.accounts.setup_links import redeem_link
from groundscribe.app import bootstrap
from groundscribe.cli import app, main
from groundscribe.db import Base
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.jobs.worker import JobContext, JobOutcome, Worker

runner = CliRunner()

GROUPS = {"worker", "contracts", "db", "users"}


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


def test_the_command_offers_exactly_four_groups() -> None:
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    for group in GROUPS:
        assert group in result.output
    assert {group.name for group in app.registered_groups} == GROUPS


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


# ---------------------------------------------------------------- accounts


def _add_account(login: str, *, role: Role = Role.USER, password: str | None = None) -> User:
    runtime = bootstrap.build_runtime()
    with runtime.transaction() as session:
        return UserDirectory(session, clock=runtime.clock).create(
            display_name=login,
            login=login,
            role=role,
            password_hash=runtime.passwords.hash(password) if password else None,
        )


def test_users_list_prints_each_account_with_its_role_and_status() -> None:
    runner.invoke(app, ["db", "upgrade"])
    _add_account("admin", role=Role.ADMINISTRATOR, password="admin correct horse")
    _add_account("writer")

    result = runner.invoke(app, ["users", "list"])

    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == ["admin\tadministrator\tactive", "writer\tuser\tpending"]


def test_users_reset_prints_a_link_that_sets_a_new_password_and_ends_sessions() -> None:
    runner.invoke(app, ["db", "upgrade"])
    admin = _add_account("admin", role=Role.ADMINISTRATOR, password="admin correct horse")
    runtime = bootstrap.build_runtime()
    with runtime.transaction() as session:
        signed_in = SessionStore(
            session, settings=runtime.account_settings, clock=runtime.clock
        ).open(admin, user_agent="")

    result = runner.invoke(app, ["users", "reset", "Admin"])

    assert result.exit_code == 0, result.output
    path = result.stdout.strip()
    assert path.startswith("/setup/") and "\n" not in path
    assert "works once" in result.stderr
    assert authenticate(runtime, signed_in.token) is None
    recovered = redeem_link(
        runtime, path.removeprefix("/setup/"), password="a brand new passphrase", user_agent=""
    )
    assert recovered.user.login == "admin"
    assert authenticate(runtime, recovered.token) is not None


def test_users_reset_refuses_a_name_nobody_has() -> None:
    runner.invoke(app, ["db", "upgrade"])

    result = runner.invoke(app, ["users", "reset", "nobody"])

    assert result.exit_code == 1
    assert "No account has the sign-in name 'nobody'." in result.stderr
    assert result.stdout == ""


def test_users_reset_refuses_a_disabled_account() -> None:
    runner.invoke(app, ["db", "upgrade"])
    writer = _add_account("writer", password="writer battery staple")
    runtime = bootstrap.build_runtime()
    with runtime.transaction() as session:
        session.get_one(User, writer.id).disabled_at = runtime.clock()

    result = runner.invoke(app, ["users", "reset", "writer"])

    assert result.exit_code == 1
    assert "disabled" in result.stderr
    assert result.stdout == ""
