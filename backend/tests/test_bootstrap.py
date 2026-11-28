"""Assembling the runtime from the environment, and what it hands out."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from groundscribe.accounts.settings import SESSION_IDLE_DAYS_ENV
from groundscribe.api import asgi
from groundscribe.api.http import SECURE_COOKIES_ENV
from groundscribe.app import bootstrap
from groundscribe.db import Base
from groundscribe.jobs.queue import JobQueue
from groundscribe.llm.generation import StructuredGenerator
from groundscribe.paths import PROMPTS_ROOT_ENV, prompts_root, repo_root
from groundscribe.provenance.recorder import ProvenanceRecorder
from groundscribe.provenance.redaction import Redactor


@pytest.fixture
def installation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Point every setting at a throwaway directory, and forget cached state after."""
    monkeypatch.setenv(bootstrap.DATABASE_URL_ENV, f"sqlite+pysqlite:///{tmp_path / 'app.db'}")
    monkeypatch.setenv(bootstrap.BLOB_ROOT_ENV, str(tmp_path / "blobs"))
    monkeypatch.setenv(bootstrap.KEY_ROOT_ENV, str(tmp_path / "keys"))
    monkeypatch.delenv(bootstrap.ENCRYPT_BLOBS_ENV, raising=False)
    bootstrap.engine.cache_clear()
    bootstrap.build_runtime.cache_clear()
    try:
        yield tmp_path
    finally:
        bootstrap.engine().dispose()
        bootstrap.engine.cache_clear()
        bootstrap.build_runtime.cache_clear()


def test_the_defaults_live_under_var_in_the_checkout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(bootstrap.DATABASE_URL_ENV, raising=False)

    assert bootstrap.DEFAULT_DATABASE_URL == "sqlite+pysqlite:///var/groundscribe.db"
    assert (bootstrap.DEFAULT_BLOB_ROOT, bootstrap.DEFAULT_KEY_ROOT) == ("var/blobs", "var/keys")
    assert bootstrap.database_url() == f"sqlite+pysqlite:///{repo_root() / 'var/groundscribe.db'}"


@pytest.mark.parametrize(
    "url",
    [
        "sqlite+pysqlite:////srv/data/app.db",
        "sqlite+pysqlite:///:memory:",
        "sqlite+pysqlite://",
        "postgresql+psycopg://app@db.example.com/app",
    ],
)
def test_an_absolute_or_non_file_url_is_used_as_given(
    url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(bootstrap.DATABASE_URL_ENV, url)
    assert bootstrap.database_url() == url


def test_a_blank_setting_is_treated_as_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(bootstrap.DATABASE_URL_ENV, "   ")
    assert bootstrap.database_url().endswith("var/groundscribe.db")


def test_the_runtime_is_built_once_from_the_environment(installation: Path) -> None:
    runtime = bootstrap.build_runtime()

    assert bootstrap.build_runtime() is runtime
    assert str(runtime.engine.url) == f"sqlite+pysqlite:///{installation / 'app.db'}"
    assert runtime.secrets.decrypt(runtime.secrets.encrypt("sk-test")) == "sk-test"
    assert (installation / "keys" / "secrets.key").exists()
    assert runtime.blobs.get(runtime.blobs.put(b"bytes").content_hash) == b"bytes"
    assert (installation / "blobs").is_dir()


def test_the_database_directory_is_created_on_first_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(
        bootstrap.DATABASE_URL_ENV, f"sqlite+pysqlite:///{tmp_path / 'fresh' / 'app.db'}"
    )
    bootstrap.engine.cache_clear()

    engine = bootstrap.engine()
    with engine.connect() as connection:
        assert connection.execute(text("SELECT 1")).scalar() == 1
    engine.dispose()
    bootstrap.engine.cache_clear()

    assert (tmp_path / "fresh").is_dir()


def test_no_job_handler_or_model_is_configured_by_the_process(installation: Path) -> None:
    assert bootstrap.JOB_HANDLERS == {}
    assert not hasattr(bootstrap.build_runtime(), "clients")


def test_runtime_transactions_commit_and_reads_see_them(installation: Path) -> None:
    runtime = bootstrap.build_runtime()
    Base.metadata.create_all(runtime.engine)

    with runtime.transaction() as session:
        job_id = JobQueue(session).enqueue(kind="echo").id
    with runtime.read_transaction() as session:
        assert JobQueue(session).get(job_id) is not None


def test_the_runtime_builds_a_recorder_and_a_generator(installation: Path) -> None:
    runtime = bootstrap.build_runtime()
    Base.metadata.create_all(runtime.engine)

    recorder = runtime.recorder(redactor=Redactor(secrets=["shh"]))
    operation = recorder.start_operation(kind="check_claims")
    failed = recorder.fail_operation(operation, error="the key shh was refused")

    assert isinstance(recorder, ProvenanceRecorder)
    assert failed.error == "the key [REDACTED:secret] was refused"
    assert isinstance(runtime.generator(), StructuredGenerator)


def test_the_prompts_root_can_be_moved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert prompts_root() == repo_root() / "prompts"
    monkeypatch.setenv(PROMPTS_ROOT_ENV, str(tmp_path))
    assert prompts_root() == tmp_path


def test_the_served_app_answers_health(installation: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(asgi, "load_env_file", lambda: {})
    monkeypatch.setattr(asgi, "configure_logging", lambda: None)

    app = asgi.served_app()

    assert TestClient(app).get("/health").json()["status"] == "ok"
    assert app.state.runtime_factory() is bootstrap.build_runtime()


def test_the_served_app_is_closed_to_a_signed_out_client(
    installation: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(asgi, "load_env_file", lambda: {})
    monkeypatch.setattr(asgi, "configure_logging", lambda: None)
    monkeypatch.setenv(SECURE_COOKIES_ENV, "1")
    Base.metadata.create_all(bootstrap.build_runtime().engine)

    client = TestClient(asgi.served_app())

    assert client.get("/auth/sessions").status_code == 401
    assert client.get("/admin/users").status_code == 401
    status = client.get("/auth/status")
    assert status.json() == {"setup_required": True, "user": None}
    assert "Secure" in status.headers["set-cookie"]


def test_the_runtime_takes_its_account_lifetimes_from_the_environment(
    installation: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(SESSION_IDLE_DAYS_ENV, "3")

    runtime = bootstrap.build_runtime()

    assert runtime.account_settings.session_idle.days == 3
    assert runtime.clock().tzinfo is not None
    assert runtime.passwords.verify(
        runtime.passwords.hash("correct horse battery"), "correct horse battery"
    )
