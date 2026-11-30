"""Assembling the runtime from the environment, and what it hands out."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url

from account_helpers import NEW_INSTALLATION
from groundscribe.accounts.settings import SESSION_IDLE_DAYS_ENV
from groundscribe.api import asgi
from groundscribe.api.http import SECURE_COOKIES_ENV
from groundscribe.app import bootstrap
from groundscribe.db import Base
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.llm.generation import StructuredGenerator
from groundscribe.paths import DATA_DIR_ENV, WEB_ROOT_ENV, repo_root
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
    for name in (
        DATA_DIR_ENV,
        bootstrap.DATABASE_URL_ENV,
        bootstrap.BLOB_ROOT_ENV,
        bootstrap.KEY_ROOT_ENV,
    ):
        monkeypatch.delenv(name, raising=False)

    assert bootstrap.database_url() == f"sqlite+pysqlite:///{repo_root() / 'var/groundscribe.db'}"
    assert bootstrap.blob_root() == repo_root() / "var" / "blobs"
    assert bootstrap.key_root() == repo_root() / "var" / "keys"


def test_the_data_directory_holds_the_database_the_blobs_and_the_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in (bootstrap.DATABASE_URL_ENV, bootstrap.BLOB_ROOT_ENV, bootstrap.KEY_ROOT_ENV):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path))

    assert bootstrap.database_url() == f"sqlite+pysqlite:///{tmp_path / 'groundscribe.db'}"
    assert bootstrap.blob_root() == tmp_path / "blobs"
    assert bootstrap.key_root() == tmp_path / "keys"


def test_each_location_can_still_be_set_on_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path / "data"))
    monkeypatch.setenv(bootstrap.DATABASE_URL_ENV, "postgresql+psycopg://app@db.example.com/app")
    monkeypatch.setenv(bootstrap.BLOB_ROOT_ENV, str(tmp_path / "elsewhere"))
    monkeypatch.setenv(bootstrap.KEY_ROOT_ENV, "var/other-keys")

    assert bootstrap.database_url() == "postgresql+psycopg://app@db.example.com/app"
    assert bootstrap.blob_root() == tmp_path / "elsewhere"
    assert bootstrap.key_root() == repo_root() / "var" / "other-keys"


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


def test_a_relative_sqlite_file_is_anchored_to_the_checkout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(bootstrap.DATABASE_URL_ENV, "sqlite+pysqlite:///var/other.db")

    assert bootstrap.database_url() == f"sqlite+pysqlite:///{repo_root() / 'var/other.db'}"


def test_a_blank_setting_is_treated_as_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(DATA_DIR_ENV, raising=False)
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


def test_the_process_runs_the_jobs_that_read_check_draft_edit_revise_and_review_and_no_model(
    installation: Path,
) -> None:
    assert set(bootstrap.JOB_HANDLERS) == {
        "extract_source",
        "check_claims",
        "draft_article",
        "propose_edits",
        "revise_article",
        "review_article",
    }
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


def test_the_served_app_answers_health(installation: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(asgi, "load_env_file", lambda: {})
    monkeypatch.setattr(asgi, "configure_logging", lambda: None)

    app = asgi.served_app()

    assert TestClient(app).get("/health").json()["status"] == "ok"
    assert app.state.runtime_factory() is bootstrap.build_runtime()


@pytest.mark.parametrize("password", ["plain", "p@ss/word:with#every%thing?", "  spaced  "])
def test_a_database_password_given_on_its_own_may_hold_any_character(
    monkeypatch: pytest.MonkeyPatch, password: str
) -> None:
    monkeypatch.setenv(bootstrap.DATABASE_URL_ENV, "postgresql+psycopg://app@db.example.com/app")
    monkeypatch.setenv(bootstrap.DATABASE_PASSWORD_ENV, password)

    url = make_url(bootstrap.database_url())

    assert (url.username, url.password, url.host, url.database) == (
        "app",
        password,
        "db.example.com",
        "app",
    )


def test_a_database_password_means_nothing_to_a_sqlite_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(bootstrap.DATABASE_URL_ENV, f"sqlite+pysqlite:///{tmp_path / 'app.db'}")
    monkeypatch.setenv(bootstrap.DATABASE_PASSWORD_ENV, "unused")

    assert bootstrap.database_url() == f"sqlite+pysqlite:///{tmp_path / 'app.db'}"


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
    assert status.json() == NEW_INSTALLATION
    assert "Secure" in status.headers["set-cookie"]


MCP_REQUEST = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
MCP_ACCEPT = {"Accept": "application/json, text/event-stream"}


def _sign_in_and_make_a_key(client: TestClient, prefix: str = "") -> str:
    """The first administrator, set up as the web app does it, and a key that person made."""
    client.get(f"{prefix}/auth/status")
    csrf = {"X-CSRF-Token": client.cookies["groundscribe_csrf"]}
    made = client.post(
        f"{prefix}/setup/admin",
        json={"display_name": "Admin", "login": "admin", "password": "admin correct horse"},
        headers=csrf,
    )
    assert made.status_code == 201, made.text
    key = client.post(f"{prefix}/settings/access-keys", json={"name": "laptop"}, headers=csrf)
    assert key.status_code == 201, key.text
    return str(key.json()["key"])


def test_the_served_app_opens_mcp_to_a_key_and_to_nothing_else(
    installation: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(asgi, "load_env_file", lambda: {})
    monkeypatch.setattr(asgi, "configure_logging", lambda: None)
    Base.metadata.create_all(bootstrap.build_runtime().engine)

    with TestClient(asgi.served_app()) as client:
        key = _sign_in_and_make_a_key(client)
        by_cookie = client.post("/mcp", json=MCP_REQUEST, headers=MCP_ACCEPT)
        client.cookies.clear()
        anonymous = client.post("/mcp", json=MCP_REQUEST, headers=MCP_ACCEPT)
        upload = client.post("/mcp/uploads", files={"file": ("a.md", b"text")})
        by_key = client.post(
            "/mcp", json=MCP_REQUEST, headers={**MCP_ACCEPT, "Authorization": f"Bearer {key}"}
        )

    assert by_cookie.status_code == anonymous.status_code == upload.status_code == 401
    assert by_key.status_code == 200
    assert by_key.json()["result"]["tools"][0]["name"] == "list_projects"


def test_the_served_site_opens_mcp_at_its_root_to_a_key_and_to_nothing_else(
    installation: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(asgi, "load_env_file", lambda: {})
    monkeypatch.setattr(asgi, "configure_logging", lambda: None)
    (installation / "index.html").write_text("<!doctype html>the page", encoding="utf-8")
    monkeypatch.setenv(WEB_ROOT_ENV, str(installation))
    Base.metadata.create_all(bootstrap.build_runtime().engine)

    with TestClient(asgi.served_site(with_worker=False)) as client:
        key = _sign_in_and_make_a_key(client, "/api")
        client.cookies.clear()
        anonymous = client.post("/mcp", json=MCP_REQUEST, headers=MCP_ACCEPT)
        by_key = client.post(
            "/mcp",
            json=MCP_REQUEST,
            headers={**MCP_ACCEPT, "Authorization": f"Bearer {key}"},
            follow_redirects=False,
        )

    assert anonymous.status_code == 401
    assert by_key.status_code == 200
    assert by_key.json()["result"]["tools"][0]["name"] == "list_projects"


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


def test_the_served_site_puts_the_api_under_a_prefix_beside_the_web_app(
    installation: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(asgi, "load_env_file", lambda: {})
    monkeypatch.setattr(asgi, "configure_logging", lambda: None)
    (installation / "index.html").write_text("<!doctype html>the page", encoding="utf-8")
    monkeypatch.setenv(WEB_ROOT_ENV, str(installation))
    Base.metadata.create_all(bootstrap.build_runtime().engine)

    client = TestClient(asgi.served_site())

    assert client.get("/projects").text == "<!doctype html>the page"
    assert client.get("/api/auth/status").json() == NEW_INSTALLATION
    assert client.get("/api/auth/sessions").status_code == 401


def test_the_served_site_runs_a_worker_unless_told_not_to(
    installation: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(asgi, "load_env_file", lambda: {})
    monkeypatch.setattr(asgi, "configure_logging", lambda: None)
    Base.metadata.create_all(bootstrap.build_runtime().engine)
    with bootstrap.build_runtime().transaction() as session:
        job_id = JobQueue(session).enqueue(kind="unregistered").id

    def status() -> JobStatus:
        with bootstrap.build_runtime().read_transaction() as session:
            return session.get_one(Job, job_id).status

    with TestClient(asgi.served_site(with_worker=False)):
        pass
    assert status() is JobStatus.PENDING

    with TestClient(asgi.served_site()) as client:
        while status() is JobStatus.PENDING:
            client.get("/health")
    # Claimed by this process's worker, and failed for want of a handler.
    assert status() is JobStatus.FAILED
    with bootstrap.build_runtime().read_transaction() as session:
        assert session.get_one(Job, job_id).claimed_by == asgi.SERVE_WORKER_ID
