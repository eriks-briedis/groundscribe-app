"""The ``groundscribe`` command: serving, worker, contract export, migrations, account recovery."""

from __future__ import annotations

import json
import os
import socket
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from sqlalchemy import inspect
from typer.testing import CliRunner

from groundscribe.accounts.directory import UserDirectory
from groundscribe.accounts.enums import Role
from groundscribe.accounts.models import User
from groundscribe.accounts.sessions import SessionStore, authenticate
from groundscribe.accounts.setup_links import redeem_link
from groundscribe.api import asgi
from groundscribe.app import bootstrap
from groundscribe.app.migrate import migration_config
from groundscribe.cli import app, main
from groundscribe.db import Base, create_engine
from groundscribe.domain.enums import ArtifactType
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.jobs.worker import JobContext, JobOutcome, Worker
from groundscribe.paths import (
    DATA_DIR_ENV,
    DATABASE_FILENAME,
    WEB_ROOT_ENV,
    DataDirectoryNotWritable,
    migrations_root,
)
from groundscribe.storage.blob_store import BlobStore
from groundscribe.storage.snapshot_store import SnapshotStore

runner = CliRunner()

GROUPS = {"worker", "contracts", "db", "users", "storage"}


@pytest.fixture(autouse=True)
def installation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A throwaway installation, and no ``.env`` from the developer's checkout."""
    monkeypatch.setenv(bootstrap.DATABASE_URL_ENV, f"sqlite+pysqlite:///{tmp_path / 'app.db'}")
    monkeypatch.setenv(bootstrap.BLOB_ROOT_ENV, str(tmp_path / "blobs"))
    monkeypatch.setenv(bootstrap.KEY_ROOT_ENV, str(tmp_path / "keys"))
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path))
    # An empty directory: no web app, whatever the developer's checkout has built.
    monkeypatch.setenv(WEB_ROOT_ENV, str(tmp_path / "web"))
    for module in (main, asgi):
        monkeypatch.setattr(module, "load_env_file", lambda: {})
        monkeypatch.setattr(module, "configure_logging", lambda: None)
    bootstrap.engine.cache_clear()
    bootstrap.build_runtime.cache_clear()
    try:
        yield tmp_path
    finally:
        bootstrap.engine().dispose()
        bootstrap.engine.cache_clear()
        bootstrap.build_runtime.cache_clear()


def test_the_command_offers_exactly_these_groups() -> None:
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


def test_db_upgrade_works_from_any_working_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    result = runner.invoke(app, ["db", "upgrade"])

    assert result.exit_code == 0, result.output
    assert "users" in inspect(bootstrap.engine()).get_table_names()
    assert list(elsewhere.iterdir()) == []


def test_migrations_are_found_through_the_package_not_the_working_directory() -> None:
    assert migration_config().get_main_option("script_location") == str(migrations_root())
    assert migration_config().config_file_name is None


def test_contracts_export_writes_the_contract(tmp_path: Path) -> None:
    target = tmp_path / "openapi.json"

    result = runner.invoke(app, ["contracts", "export", "--path", str(target)])

    assert result.exit_code == 0, result.output
    assert "/health" in json.loads(target.read_text(encoding="utf-8"))["paths"]


def test_contracts_export_outside_a_checkout_needs_to_be_told_where(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(main, "contract_path", lambda: None)

    result = runner.invoke(app, ["contracts", "export"])

    assert result.exit_code == 1
    assert "--path" in result.output


def _stored_long_ago(content: bytes, *, referenced: bool) -> str:
    """A blob put a day ago, with or without a snapshot row that refers to it."""
    runtime = bootstrap.build_runtime()
    with runtime.transaction() as session:
        if referenced:
            digest = (
                SnapshotStore(session, runtime.blobs)
                .write(artifact_type=ArtifactType.DOCUMENT, content=content)
                .content_hash
            )
        else:
            digest = runtime.blobs.put(content).content_hash
    yesterday = time.time() - 86_400
    os.utime(bootstrap.blob_root() / digest[:2] / digest[2:], (yesterday, yesterday))
    return digest


def test_storage_prune_only_reports_unless_told_to_apply() -> None:
    runner.invoke(app, ["db", "upgrade"])
    kept = _stored_long_ago(b"a saved revision", referenced=True)
    orphan = _stored_long_ago(b"a superseded autosave", referenced=False)
    store = BlobStore(bootstrap.blob_root())

    result = runner.invoke(app, ["storage", "prune"])

    assert result.exit_code == 0, result.output
    assert "1 stored file" in result.output and "--apply" in result.output
    assert set(store.digests()) == {kept, orphan}


def test_storage_prune_apply_deletes_what_no_snapshot_refers_to() -> None:
    runner.invoke(app, ["db", "upgrade"])
    kept = _stored_long_ago(b"a saved revision", referenced=True)
    _stored_long_ago(b"a superseded autosave", referenced=False)
    just_written = bootstrap.build_runtime().blobs.put(b"a save still in flight").content_hash
    store = BlobStore(bootstrap.blob_root())

    result = runner.invoke(app, ["storage", "prune", "--apply"])

    assert result.exit_code == 0, result.output
    assert "Deleted 1 stored file" in result.output
    assert set(store.digests()) == {kept, just_written}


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
    runner.invoke(app, ["db", "upgrade"])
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


# ---------------------------------------------------------------- the data directory


def _nothing_was_made(directory: Path) -> None:
    assert sorted(path.name for path in directory.iterdir()) == []


@pytest.fixture
def empty_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A data directory with nothing in it, as the only place the commands may look.

    The installation fixture points the database, blobs and keys at files of their own; here they
    are left to follow the data directory, which is what a person who forgot ``--data-dir`` meets.
    """
    for name in (bootstrap.DATABASE_URL_ENV, bootstrap.BLOB_ROOT_ENV, bootstrap.KEY_ROOT_ENV):
        monkeypatch.delenv(name)
    empty = tmp_path / "somewhere-else"
    empty.mkdir()
    monkeypatch.setenv(DATA_DIR_ENV, str(empty))
    return empty


@pytest.mark.parametrize(
    "command",
    [
        ["users", "list"],
        ["users", "reset", "someone"],
        ["storage", "prune"],
        ["worker", "run", "--once"],
    ],
    ids=lambda command: " ".join(command[:2]),
)
def test_a_command_that_only_uses_what_is_there_refuses_where_there_is_no_database(
    empty_directory: Path, command: list[str]
) -> None:
    result = runner.invoke(app, command)

    assert result.exit_code == 1
    assert result.output.strip() == (
        f"No GroundScribe database was found in {empty_directory}. "
        "Pass --data-dir or set GROUNDSCRIBE_DATA_DIR."
    )
    assert result.exception is None or isinstance(result.exception, SystemExit)
    _nothing_was_made(empty_directory)


def test_a_database_without_a_schema_is_no_database_either(tmp_path: Path) -> None:
    (tmp_path / "app.db").write_bytes(b"")

    result = runner.invoke(app, ["users", "list"])

    assert result.exit_code == 1
    assert "No GroundScribe database was found" in result.output


def test_a_database_server_without_a_schema_is_refused_without_naming_a_directory(
    empty_directory: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The server is reached and has no tables: the sentence names it, no path, no credential."""
    server = (
        "postgresql+psycopg://some-user:some-password@db.invalid:5432/groundscribe?sslmode=require"
    )
    monkeypatch.setenv(bootstrap.DATABASE_URL_ENV, server)
    monkeypatch.setattr(main, "engine", lambda: create_engine("sqlite+pysqlite:///:memory:"))

    result = runner.invoke(app, ["users", "list"])

    assert result.exit_code == 1
    assert result.output.strip() == (
        "The database postgresql+psycopg://db.invalid:5432/groundscribe has no GroundScribe "
        "tables. Make them with: groundscribe db upgrade"
    )
    _nothing_was_made(empty_directory)


@pytest.mark.parametrize(
    "command",
    [
        ["users", "list"],
        ["users", "reset", "someone"],
        ["storage", "prune"],
        ["worker", "run", "--once"],
        ["db", "upgrade"],
    ],
    ids=lambda command: " ".join(command[:2]),
)
def test_every_command_that_opens_the_data_directory_takes_it_as_an_option(
    empty_directory: Path, tmp_path: Path, command: list[str]
) -> None:
    named = tmp_path / "named"
    named.mkdir()

    result = runner.invoke(app, [*command, "--data-dir", str(named)])

    if command[:2] == ["db", "upgrade"]:
        assert result.exit_code == 0, result.output
        assert (named / DATABASE_FILENAME).is_file()
    else:
        assert f"No GroundScribe database was found in {named}." in result.output
    _nothing_was_made(empty_directory)


def test_the_option_beats_the_environment_and_names_the_database_to_use(
    empty_directory: Path, tmp_path: Path
) -> None:
    named = tmp_path / "named"

    made = runner.invoke(app, ["db", "upgrade", "--data-dir", str(named)])
    bootstrap.engine.cache_clear()
    bootstrap.build_runtime.cache_clear()
    listed = runner.invoke(app, ["users", "list", "--data-dir", str(named)])

    assert (made.exit_code, listed.exit_code) == (0, 0)
    assert listed.output == ""
    _nothing_was_made(empty_directory)


def test_db_upgrade_in_a_directory_nobody_can_write_to_says_so_in_a_sentence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse() -> Path:
        raise DataDirectoryNotWritable("The data directory is not writable by this user.")

    monkeypatch.setattr(main, "ensure_data_dir", refuse)

    result = runner.invoke(app, ["db", "upgrade"])

    assert result.exit_code == 1
    assert result.output.strip() == "The data directory is not writable by this user."


# ---------------------------------------------------------------- serve


@dataclass
class Served:
    """What ``serve`` handed the server, instead of a server running."""

    configs: list[uvicorn.Config] = field(default_factory=list)
    sockets: list[list[socket.socket] | None] = field(default_factory=list)
    with_worker: list[bool] = field(default_factory=list)

    @property
    def config(self) -> uvicorn.Config:
        (config,) = self.configs
        return config


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> Iterator[Served]:
    """Stand in for the server: bind nothing, serve nothing, record what was asked."""
    seen = Served()
    listening = socket.socket()
    build_site = asgi.served_site

    def run(self: uvicorn.Server, sockets: list[socket.socket] | None = None) -> None:
        seen.configs.append(self.config)
        seen.sockets.append(sockets)

    def site(*, with_worker: bool = True) -> Any:
        seen.with_worker.append(with_worker)
        return build_site(with_worker=with_worker)

    monkeypatch.setattr(uvicorn.Config, "bind_socket", lambda self: listening)
    monkeypatch.setattr(uvicorn.Server, "run", run)
    monkeypatch.setattr(main, "served_site", site)
    try:
        yield seen
    finally:
        listening.close()


def test_serve_migrates_then_serves_and_says_where(served: Served) -> None:
    result = runner.invoke(app, ["serve"])

    assert result.exit_code == 0, result.output
    assert "users" in inspect(bootstrap.engine()).get_table_names()
    assert (served.config.host, served.config.port) == ("127.0.0.1", 8000)
    assert served.sockets[0] is not None and len(served.sockets[0]) == 1
    assert "GroundScribe is running at http://127.0.0.1:8000" in result.output.splitlines()
    assert served.with_worker == [True]


def test_serve_on_first_run_says_the_administrator_is_created_in_the_browser(
    served: Served,
) -> None:
    first = runner.invoke(app, ["serve"])
    _add_account("admin", role=Role.ADMINISTRATOR, password="admin correct horse")
    later = runner.invoke(app, ["serve"])

    assert main.FIRST_RUN in first.output.splitlines()
    assert "administrator account" in main.FIRST_RUN
    assert main.FIRST_RUN not in later.output


def test_serve_says_how_to_build_the_web_app_when_there_is_none(
    served: Served, tmp_path: Path
) -> None:
    without = runner.invoke(app, ["serve"])
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "index.html").write_text("<!doctype html>", encoding="utf-8")
    with_build = runner.invoke(app, ["serve"])

    assert main.BUILD_WEB_APP in without.output.splitlines()
    assert "npm --prefix frontend ci && npm --prefix frontend run build" in main.BUILD_WEB_APP
    assert main.BUILD_WEB_APP not in with_build.output


def test_serve_listens_where_it_is_told(served: Served) -> None:
    result = runner.invoke(app, ["serve", "--host", "0.0.0.0", "--port", "8123"])

    assert (served.config.host, served.config.port) == ("0.0.0.0", 8123)
    # Every interface is not an address a browser can open.
    assert "GroundScribe is running at http://localhost:8123" in result.output


def test_an_ipv6_address_is_bracketed() -> None:
    assert main._address("::1", 8000) == "http://[::1]:8000"
    assert main._address("::", 8000) == "http://localhost:8000"


def test_serve_leaves_forwarded_headers_to_the_application(served: Served) -> None:
    runner.invoke(app, ["serve"])

    assert served.config.proxy_headers is False
    assert served.config.timeout_graceful_shutdown == main.CONNECTION_GRACE_SECONDS


def test_serve_without_a_worker_runs_none(served: Served) -> None:
    result = runner.invoke(app, ["serve", "--no-worker"])

    assert result.exit_code == 0, result.output
    assert served.with_worker == [False]


def test_serve_keeps_everything_under_the_data_directory_it_is_given(
    served: Served, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in (bootstrap.DATABASE_URL_ENV, bootstrap.BLOB_ROOT_ENV, bootstrap.KEY_ROOT_ENV):
        monkeypatch.delenv(name)
    bootstrap.engine.cache_clear()
    bootstrap.build_runtime.cache_clear()
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["serve", "--data-dir", "chosen"])

    assert result.exit_code == 0, result.output
    chosen = tmp_path / "chosen"
    assert os.environ[DATA_DIR_ENV] == str(chosen)
    assert (chosen / "groundscribe.db").is_file()
    runtime = bootstrap.build_runtime()
    runtime.secrets.encrypt("sk-test")
    runtime.blobs.put(b"bytes")
    key = chosen / "keys" / "secrets.key"
    assert key.stat().st_mode & 0o777 == 0o600
    assert key.parent.stat().st_mode & 0o777 == 0o700
    assert (chosen / "blobs").is_dir()


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
def test_serve_refuses_a_data_directory_it_cannot_write_to(served: Served, tmp_path: Path) -> None:
    read_only = tmp_path / "read-only"
    read_only.mkdir(mode=0o500)

    result = runner.invoke(app, ["serve", "--data-dir", str(read_only)])

    assert result.exit_code == 1
    assert result.stderr.strip() == (
        f"The data directory {read_only} is not writable by this user; "
        f"fix its ownership or choose another with --data-dir or {DATA_DIR_ENV}."
    )
    assert served.configs == []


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
