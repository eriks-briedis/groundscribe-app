"""What anyone who can reach the server is told: the health check, the error pages, the contract.

None of it may carry a stack trace, a version of anything but the application,
the settings the server runs with, or a value a request or an exception held.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from account_helpers import Browser
from groundscribe import __version__
from groundscribe.api.app import PUBLIC_PATHS, Health
from groundscribe.api.openapi import build_schema, contract_app
from groundscribe.api.site import create_site
from groundscribe.provenance.redaction import Redactor
from secret_scan import ACCOUNT_PASSWORD, MODEL_KEY, Scene, assert_nothing_leaked

#: What a page of an error would show if it showed where the code is, or what it was running on.
SIGNS_OF_A_TRACE = re.compile(
    r"Traceback|site-packages|\.py\b|line \d+|sqlalchemy|starlette|fastapi|uvicorn|pydantic"
    r"|python/?3",
    re.IGNORECASE,
)
DEPENDENCIES = ("fastapi", "starlette", "uvicorn", "sqlalchemy", "pydantic", "httpx", "alembic")


def _plain(text: str) -> None:
    assert not SIGNS_OF_A_TRACE.search(text), text


# ---------------------------------------------------------------- health


def test_health_says_it_is_up_and_the_version_of_the_application_and_nothing_else(
    app: FastAPI,
) -> None:
    response = TestClient(app).get("/health")

    assert response.json() == {"status": "ok", "version": __version__}
    assert set(response.json()) == set(Health.model_fields)
    assert {name.lower() for name in response.headers} <= {
        "content-length",
        "content-type",
        "x-content-type-options",
        "cache-control",
        "set-cookie",
    }
    _plain(response.text + str(dict(response.headers)))


# ---------------------------------------------------------------- the interactive documentation


DOCUMENTATION = ["/docs", "/docs/", "/redoc", "/openapi.json"]


@pytest.mark.parametrize("path", DOCUMENTATION)
def test_the_interactive_documentation_and_the_contract_are_not_served(
    scene: Scene, app: FastAPI, tmp_path: Path, path: str
) -> None:
    """Not to anyone: a signed-out client is refused as for any other path, a signed-in one is told
    there is nothing there."""
    assert path not in PUBLIC_PATHS
    assert TestClient(app).get(path).status_code == 401
    assert scene.writer.get(path).status_code == 404
    page = tmp_path / "web"
    page.mkdir()
    (page / "index.html").write_text("<!doctype html><title>GroundScribe</title>", encoding="utf-8")
    site = TestClient(create_site(app, web_root=page))
    served = site.get(path)
    assert "openapi" not in served.text.lower() and "swagger" not in served.text.lower()
    assert site.get(f"/api{path}").status_code == 401


# ---------------------------------------------------------------- error pages


def _signed_in_without_raising(scene: Scene, new_browser: Callable[..., Browser]) -> Browser:
    browser = scene.evidence.browse(new_browser(raise_server_exceptions=False))
    assert browser.sign_in("writer", ACCOUNT_PASSWORD).status_code == 200
    return browser


@pytest.fixture
def broken_route(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A job lookup that fails with an exception that holds a password and a key."""

    def fall_over(*_arguments: Any, **_options: Any) -> None:
        raise RuntimeError(
            f"fell over holding {ACCOUNT_PASSWORD} and {MODEL_KEY} in /etc/secret.py"
        )

    monkeypatch.setattr("groundscribe.api.routes.jobs.load_owned", fall_over)
    yield


def test_the_error_pages_say_what_was_wrong_with_the_request_and_nothing_about_the_server(
    scene: Scene, new_browser: Callable[..., Browser], broken_route: None
) -> None:
    browser = _signed_in_without_raising(scene, new_browser)
    typed = {"login": ["a", "list"], "password": ACCOUNT_PASSWORD, "extra": MODEL_KEY}

    not_found = browser.get("/no/such/path")
    wrong_method = browser.delete("/health")
    refused = browser.post("/auth/sign-in", json=typed)
    unreadable = browser.post(
        "/auth/sign-in",
        content=b'{"login": ' + MODEL_KEY.encode(),
        headers={"content-type": "application/json"},
    )
    broken = browser.get("/jobs/anything")

    assert (not_found.status_code, not_found.json()) == (404, {"detail": "Not Found"})
    assert (wrong_method.status_code, wrong_method.json()) == (
        405,
        {"detail": "Method Not Allowed"},
    )
    assert refused.status_code == 422
    assert {error["loc"][-1] for error in refused.json()["detail"]} == {"login"}
    assert unreadable.status_code == 422
    assert (broken.status_code, broken.text) == (500, "Internal Server Error")
    for response in (not_found, wrong_method, refused, unreadable, broken):
        _plain(response.text + str(dict(response.headers)))
    assert_nothing_leaked(scene.evidence)


# ---------------------------------------------------------------- the contract


def _strings(value: Any) -> Iterator[str]:
    """Every string a JSON document holds as a value: descriptions, defaults, examples, names."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for member in value.values():
            yield from _strings(member)
    elif isinstance(value, list):
        for member in value:
            yield from _strings(member)


def _answered_with(schema: dict[str, Any]) -> set[str]:
    """The names of the schemas some route answers with, and of everything they hold."""
    schemas = schema["components"]["schemas"]
    pending = [
        content["schema"]
        for path in schema["paths"].values()
        for operation in path.values()
        for response in operation["responses"].values()
        for content in response.get("content", {}).values()
    ]
    found: set[str] = set()
    while pending:
        node = pending.pop()
        if isinstance(node, dict):
            reference = node.get("$ref")
            if isinstance(reference, str):
                name = reference.rsplit("/", 1)[1]
                if name not in found:
                    found.add(name)
                    pending.append(schemas[name])
            pending.extend(node.values())
        elif isinstance(node, list):
            pending.extend(node)
    return found


def test_the_contract_holds_no_value_that_looks_like_a_credential_or_a_setting() -> None:
    schema = build_schema(contract_app())
    redactor = Redactor()

    assert [text for text in _strings(schema) if redactor.redact_text(text) != text] == []
    assert set(schema) == {"openapi", "info", "paths", "components"}
    assert set(schema["info"]) == {"title", "version", "description"}


def test_no_route_answers_with_a_password_a_hash_a_key_or_a_cookie() -> None:
    schema = build_schema(contract_app())
    named = re.compile(r"hash|password|api_key|^key$|secret|cookie|csrf|token", re.IGNORECASE)
    answered = {
        (name, field)
        for name in _answered_with(schema)
        for field in schema["components"]["schemas"][name].get("properties", {})
        if named.search(field)
    }

    # A model key is answered as whether there is one. A link token is answered once, to the
    # administrator who made it, and an access key once, to the user who made it. A content
    # hash names a file's bytes, which is what makes two versions of a source tell apart: it
    # opens nothing. The tokens a model call used are counts of them, not tokens that open anything.
    assert answered == {
        *(
            (name, field)
            for name in ("CallOut", "OperationSummaryOut", "OperationDetail")
            for field in ("input_tokens", "output_tokens")
        ),
        *(("CallOut", field) for field in ("cached_input_tokens", "reasoning_tokens")),
        ("ModelConnectionOut", "has_api_key"),
        ("IssuedSetupToken", "setup_token"),
        ("CreatedAccessKey", "key"),
        ("SourceRevisionOut", "content_hash"),
        ("UploadedFile", "content_hash"),
    }
