"""The access check: every route needs a session unless it is on the public list."""

from __future__ import annotations

import re
from collections.abc import Callable

from fastapi import FastAPI
from fastapi.testclient import TestClient

from account_helpers import ADMIN_PASSWORD, Browser
from groundscribe.api.app import create_app, is_public
from groundscribe.api.deps import UNAUTHENTICATED
from groundscribe.api.key_access import KEY_REQUIRED, is_key_path
from groundscribe.api.openapi import build_schema
from groundscribe.app.runtime import Runtime

#: Every operation a signed-out client may call. A new entry is a decision.
PUBLIC_OPERATIONS = {
    ("GET", "/health"),
    ("GET", "/auth/status"),
    ("POST", "/auth/sign-in"),
    ("POST", "/setup/admin"),
    ("GET", "/setup/tokens/{token}"),
    ("POST", "/setup/tokens/{token}"),
}


def _operations(app: FastAPI) -> set[tuple[str, str]]:
    return {
        (method.upper(), path)
        for path, methods in build_schema(app)["paths"].items()
        for method in methods
    }


def _concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "anything", path)


def test_a_signed_out_client_gets_401_from_every_route_but_the_public_ones(
    app: FastAPI, browser: Browser
) -> None:
    operations = _operations(app)
    assert len(operations) >= 18

    answers = {
        (method, path): browser.request(method, _concrete(path), json={})
        for method, path in sorted(operations)
    }

    refused = {operation for operation, answer in answers.items() if answer.status_code == 401}
    assert operations - refused == PUBLIC_OPERATIONS
    assert all(
        answers[operation].json()
        == {"detail": KEY_REQUIRED if is_key_path(operation[1]) else UNAUTHENTICATED}
        for operation in refused
    )


def test_every_claim_route_is_behind_the_access_check(app: FastAPI, browser: Browser) -> None:
    claim_operations = {operation for operation in _operations(app) if "/claims" in operation[1]}

    answers = [
        browser.request(method, _concrete(path), json={})
        for method, path in sorted(claim_operations)
    ]

    assert len(claim_operations) == 9
    assert [(answer.status_code, answer.json()) for answer in answers] == [
        (401, {"detail": UNAUTHENTICATED})
    ] * 9


def test_every_draft_route_is_behind_the_access_check(app: FastAPI, browser: Browser) -> None:
    draft_operations = {operation for operation in _operations(app) if "/draft" in operation[1]}

    answers = [
        browser.request(method, _concrete(path), json={})
        for method, path in sorted(draft_operations)
    ]

    assert len(draft_operations) == 3
    assert [(answer.status_code, answer.json()) for answer in answers] == [
        (401, {"detail": UNAUTHENTICATED})
    ] * 3


def test_the_public_operations_are_exactly_the_allow_list(app: FastAPI) -> None:
    assert {
        operation for operation in _operations(app) if is_public(_concrete(operation[1]))
    } == PUBLIC_OPERATIONS


def test_a_path_that_does_not_exist_is_401_for_a_signed_out_client(browser: Browser) -> None:
    assert browser.get("/no-such-route").status_code == 401
    assert browser.get("/openapi.json").status_code == 401
    assert browser.get("/admin").status_code == 401


def test_a_made_up_session_cookie_is_401(new_browser: Callable[..., Browser]) -> None:
    browser = new_browser()
    browser.http.cookies.set("groundscribe_session", "made-up")

    assert browser.get("/auth/sessions").status_code == 401
    assert browser.get("/auth/status").json()["user"] is None


def test_a_signed_in_client_passes_the_check(admin: Browser) -> None:
    assert admin.get("/auth/sessions").status_code == 200
    assert admin.get("/no-such-route").status_code == 404


def test_routes_for_a_signed_in_user_refuse_even_without_an_access_check(
    runtime: Runtime,
) -> None:
    """An application wired without the check must not serve anyone's data."""
    unguarded = create_app(runtime_factory=lambda: runtime)
    Browser(unguarded).setup_admin(password=ADMIN_PASSWORD)
    signed_out = TestClient(unguarded)

    for path in (
        "/auth/sessions",
        "/admin/users",
        "/jobs/anything",
        "/jobs/anything/events",
        "/projects",
        "/projects/anything",
        "/projects/anything/articles",
        "/projects/anything/articles/anything/document",
        "/projects/anything/articles/anything/revisions",
        "/projects/anything/sources",
        "/projects/anything/sources/search?q=anything",
        "/projects/anything/sources/anything",
        "/projects/anything/sources/anything/revisions/1/segments",
        "/projects/anything/sources/anything/revisions/1/changes",
        "/projects/anything/sources/anything/revisions/1/text",
        "/projects/anything/sources/anything/revisions/1/original",
        "/settings/api-types",
        "/settings/model-connection",
        "/settings/access-keys",
    ):
        response = signed_out.get(path)
        assert (response.status_code, response.json()) == (401, {"detail": UNAUTHENTICATED})
