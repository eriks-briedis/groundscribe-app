"""The command line, run against an installation that holds every kind of secret.

What a command prints, what it logs and what it leaves in the data directory are
searched like everything else. The one thing a command may print is the link
``users reset`` exists to print.
"""

from __future__ import annotations

import logging
import os
import socket
import subprocess
import sys
import traceback
from collections.abc import Iterator
from pathlib import Path

import pytest
import uvicorn
from alembic import command
from sqlalchemy import text
from sqlalchemy.engine import Engine
from typer.testing import CliRunner, Result

from connection_helpers import Clients, saved
from drafting_helpers import ask, new_project
from groundscribe.app import bootstrap
from groundscribe.app.migrate import migration_config
from groundscribe.cli import app
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.observability.logging import LOGGER_ROOT
from groundscribe.paths import DATA_DIR_ENV
from hostile_endpoints import FAILURES
from log_helpers import Captured
from secret_scan import (
    DATABASE_PASSWORD,
    MODEL_KEY,
    Evidence,
    Scene,
    Secret,
    assert_nothing_leaked,
    find_leaks,
)

runner = CliRunner()

UNREACHABLE_DATABASE = "postgresql+psycopg://groundscribe{password}@127.0.0.1:1/groundscribe"


@pytest.fixture
def installation(
    scene: Scene, file_engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Scene]:
    """The scene's own database, blobs and keys, as the command line finds them.

    The database is the one the scene was made in, whichever the suite runs on: a
    file of the test's own, or the external one named by the environment.
    """
    monkeypatch.setenv(
        bootstrap.DATABASE_URL_ENV, file_engine.url.render_as_string(hide_password=False)
    )
    monkeypatch.setenv(bootstrap.BLOB_ROOT_ENV, str(tmp_path / "blobs"))
    monkeypatch.setenv(bootstrap.KEY_ROOT_ENV, str(tmp_path / "keys"))
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path))
    monkeypatch.setattr("groundscribe.cli.main.load_env_file", lambda: {})
    bootstrap.engine.cache_clear()
    bootstrap.build_runtime.cache_clear()
    # Made by the test's schema, not by migrating: the database says it is up to date.
    command.stamp(migration_config(), "head")
    ours = logging.getLogger(LOGGER_ROOT)
    before = (list(ours.handlers), ours.propagate)
    ours.addHandler(scene.evidence.captured)
    try:
        yield scene
    finally:
        # ``configure_logging`` adds a handler writing to the stream of the command that ran.
        ours.handlers[:] = before[0]
        ours.propagate = before[1]
        bootstrap.engine().dispose()
        bootstrap.engine.cache_clear()
        bootstrap.build_runtime.cache_clear()
        # The stamp is a table the schema's own ``drop_all`` does not know of.
        with file_engine.begin() as connection:
            connection.execute(text("DROP TABLE IF EXISTS alembic_version"))


def _run(evidence: Evidence, *arguments: str) -> Result:
    """One command, with everything it printed and every traceback counted as evidence."""
    result = runner.invoke(app, list(arguments))
    printed = result.output
    if result.exc_info is not None and not isinstance(result.exception, SystemExit):
        printed += "".join(traceback.format_exception(*result.exc_info))
    evidence.print_out(" ".join(arguments), printed)
    return result


def test_the_accounts_commands_print_nothing_but_the_link_they_exist_to_print(
    installation: Scene,
) -> None:
    evidence = installation.evidence

    listed = _run(evidence, "users", "list")
    reset = _run(evidence, "users", "reset", "writer")
    assert _run(evidence, "users", "reset", "nobody").exit_code == 1
    assert _run(evidence, "storage", "prune").exit_code == 0

    assert listed.stdout.splitlines() == ["admin\tadministrator\tactive", "writer\tuser\tactive"]
    link = reset.stdout.strip()
    assert link.startswith("/setup/")
    assert_nothing_leaked(evidence)
    printed_it = find_leaks([Secret("link token", link.removeprefix("/setup/"))], evidence.sinks())
    assert {leak.sink for leak in printed_it} == {"cli: users reset writer"}


@pytest.mark.parametrize(
    "behaviour",
    ["rejected key, as json", "redirect to an address with credentials", "stream that breaks off"],
)
def test_a_worker_running_a_job_that_fails_logs_and_prints_no_secret(
    installation: Scene, monkeypatch: pytest.MonkeyPatch, behaviour: str
) -> None:
    writer, evidence = installation.writer, installation.evidence
    saved(writer, api_key=MODEL_KEY)
    project = new_project(writer)
    job_id = ask(writer, project, pointers="Why the eval failed").json()["job_id"]
    endpoint = Clients(FAILURES[behaviour])
    monkeypatch.setattr("groundscribe.connections.targets.build_client", endpoint)

    result = _run(evidence, "worker", "run", "--once")

    assert result.exit_code == 0, result.output
    assert "ran 1 job(s)" in result.output
    with bootstrap.build_runtime().read_transaction() as session:
        assert session.get_one(Job, job_id).status is JobStatus.FAILED
    assert any(
        MODEL_KEY in value for request in endpoint.requests for value in request.headers.values()
    )
    assert "job.failed" in evidence.captured.everything()
    assert_nothing_leaked(evidence)


def test_migrating_a_new_database_prints_and_logs_no_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, logged_everywhere: Captured
) -> None:
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path))
    monkeypatch.setenv(bootstrap.DATABASE_URL_ENV, f"sqlite+pysqlite:///{tmp_path / 'new.db'}")
    monkeypatch.setenv(bootstrap.DATABASE_PASSWORD_ENV, DATABASE_PASSWORD)
    monkeypatch.setattr("groundscribe.cli.main.load_env_file", lambda: {})
    bootstrap.engine.cache_clear()

    result = runner.invoke(app, ["db", "upgrade"])

    bootstrap.engine().dispose()
    bootstrap.engine.cache_clear()
    assert result.exit_code == 0, result.output
    assert not find_leaks(
        [Secret("database password", DATABASE_PASSWORD)],
        {"output": result.output, "log": logged_everywhere.everything()},
    )


def test_serving_logs_and_prints_no_secret(
    installation: Scene, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``serve`` as far as it can go without taking a port: it migrates, builds and announces."""
    listening = socket.socket()
    monkeypatch.setattr(uvicorn.Config, "bind_socket", lambda self: listening)
    monkeypatch.setattr(uvicorn.Server, "run", lambda self, sockets=None: None)
    try:
        result = _run(installation.evidence, "serve")
    finally:
        listening.close()

    assert result.exit_code == 0, result.output
    assert "GroundScribe is running at" in result.output
    assert_nothing_leaked(installation.evidence)


CRASH = """
import groundscribe.cli.main as main

@main.app.command("crash")
def crash() -> None:
    held_by_the_function = "{key}"
    raise RuntimeError("the command broke")

main.run()
"""


def test_a_command_that_crashes_prints_its_traceback_without_the_variables_it_held() -> None:
    finished = subprocess.run(
        [sys.executable, "-c", CRASH.format(key=MODEL_KEY), "crash"],
        env={**os.environ, "COLUMNS": "200"},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    shown = finished.stdout + finished.stderr
    assert "the command broke" in shown
    assert not find_leaks([Secret("model key", MODEL_KEY, fragments=True)], {"output": shown})
    assert app.pretty_exceptions_show_locals is False


@pytest.mark.parametrize("command", [["db", "upgrade"], ["serve"]])
@pytest.mark.parametrize("separately", [False, True], ids=["in the url", "apart from it"])
def test_a_database_that_cannot_be_reached_is_reported_without_its_password(
    tmp_path: Path, command: list[str], separately: bool
) -> None:
    environment = {
        **os.environ,
        "LC_ALL": "C",
        DATA_DIR_ENV: str(tmp_path),
        bootstrap.DATABASE_URL_ENV: UNREACHABLE_DATABASE.format(
            password="" if separately else f":{DATABASE_PASSWORD}"
        ),
        bootstrap.DATABASE_PASSWORD_ENV: DATABASE_PASSWORD if separately else "",
    }

    finished = subprocess.run(
        [sys.executable, "-c", "from groundscribe.cli.main import run; run()", *command],
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert finished.returncode != 0
    assert "Connection refused" in finished.stdout + finished.stderr
    leaks = find_leaks(
        [Secret("database password", DATABASE_PASSWORD)],
        {"stdout": finished.stdout, "stderr": finished.stderr},
    )
    assert not leaks, [str(leak) for leak in leaks]
