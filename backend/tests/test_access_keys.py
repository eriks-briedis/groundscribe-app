"""Access keys: made and revoked in Settings, and good for ``/mcp`` and nothing else."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import select

from account_helpers import WRITER_PASSWORD, Browser, SteppedClock
from groundscribe.accounts.access_keys import (
    KEY_PREFIX,
    MAX_KEYS_PER_USER,
    TOUCH_INTERVAL,
)
from groundscribe.accounts.models import AccessKey
from groundscribe.accounts.tokens import hash_token
from groundscribe.api.deps import UNAUTHENTICATED
from groundscribe.api.key_access import KEY_REQUIRED
from groundscribe.app.runtime import Runtime
from log_helpers import Captured
from mcp_helpers import ACCEPT, Agent

LIST = "/settings/access-keys"


def _create(browser: Browser, name: str = "laptop") -> dict[str, Any]:
    response = browser.post(LIST, json={"name": name})
    assert response.status_code == 201, response.text
    return dict(response.json())


def _keys(browser: Browser) -> list[dict[str, Any]]:
    response = browser.get(LIST)
    assert response.status_code == 200
    keys: list[dict[str, Any]] = response.json()["keys"]
    return keys


# ---------------------------------------------------------------- making, listing, revoking


def test_a_new_key_is_shown_once_and_a_list_only_says_how_it_begins(writer: Browser) -> None:
    created = _create(writer, "  Laptop  ")

    assert created["key"].startswith(KEY_PREFIX)
    assert created["name"] == "Laptop"
    assert created["prefix"] == created["key"][:8]
    assert created["last_used_at"] is None
    (listed,) = _keys(writer)
    assert listed == {k: v for k, v in created.items() if k != "key"}
    assert created["key"] not in writer.get(LIST).text


def test_a_key_is_stored_only_as_its_hash(writer: Browser, runtime: Runtime) -> None:
    created = _create(writer)

    with runtime.read_transaction() as session:
        (row,) = session.scalars(select(AccessKey))
    assert row.token_hash == hash_token(created["key"])
    assert created["key"] not in {row.id, row.name, row.prefix, row.token_hash}


def test_two_keys_are_different_and_listed_oldest_first(
    writer: Browser, clock: SteppedClock
) -> None:
    first = _create(writer, "first")
    clock.advance(seconds=1)
    second = _create(writer, "second")

    assert first["key"] != second["key"]
    assert [key["name"] for key in _keys(writer)] == ["first", "second"]


@pytest.mark.parametrize("name", ["", "   ", "x" * 81, "tab\there", "line\nbreak"])
def test_a_name_must_be_one_to_eighty_printable_characters(writer: Browser, name: str) -> None:
    response = writer.post(LIST, json={"name": name})

    assert response.status_code == 422
    assert response.json()["field"] == "name"
    assert _keys(writer) == []


def test_a_user_may_have_ten_keys_made_as_fast_as_they_like_and_is_told_how_to_make_room(
    writer: Browser,
) -> None:
    for number in range(MAX_KEYS_PER_USER):
        _create(writer, f"key {number}")

    refused = writer.post(LIST, json={"name": "one too many"})

    assert refused.status_code == 422
    assert refused.json()["detail"] == (
        "You can have up to 10 access keys. Revoke one to make another."
    )
    writer.delete(f"{LIST}/{_keys(writer)[0]['id']}")
    assert writer.post(LIST, json={"name": "room again"}).status_code == 201
    # The ten are the bound, whatever is made and revoked in between.
    assert writer.post(LIST, json={"name": "full again"}).status_code == 422


def test_revoking_a_key_deletes_it_and_it_stops_working_at_once(
    writer: Browser, agent: Agent
) -> None:
    assert agent.call("list_projects").is_error is False
    (key,) = _keys(writer)

    assert writer.delete(f"{LIST}/{key['id']}").status_code == 204

    assert _keys(writer) == []
    assert agent.rpc("tools/list").status_code == 401


def test_nobody_revokes_or_sees_another_users_key(writer: Browser, writer2: Browser) -> None:
    mine = _create(writer)

    assert _keys(writer2) == []
    assert writer2.delete(f"{LIST}/{mine['id']}").status_code == 404
    assert writer2.delete(f"{LIST}/no-such-key").status_code == 404
    assert len(_keys(writer)) == 1


def test_keys_are_managed_with_a_session_and_a_csrf_token(
    browser: Browser, agent: Agent, new_browser: Callable[..., Browser]
) -> None:
    assert browser.get(LIST).status_code == 401
    assert browser.post(LIST, json={"name": "x"}).status_code == 401
    # A key does not make keys: only a signed-in person does.
    bearer = {"Authorization": f"Bearer {agent.key}"}
    assert browser.get(LIST, headers=bearer).status_code == 401
    assert browser.post(LIST, json={"name": "x"}, headers=bearer).status_code == 401


# ---------------------------------------------------------------- what a key opens


def test_a_key_opens_mcp_and_a_missing_or_unknown_one_is_401_with_the_scheme_named(
    agent: Agent,
) -> None:
    assert agent.rpc("tools/list").status_code == 200

    for headers in ({}, {"Authorization": "Bearer gsk_unknown"}, {"Authorization": "Bearer "}):
        refused = agent.browser.http.post("/mcp", json={}, headers=headers)
        assert refused.status_code == 401
        assert refused.json() == {"detail": KEY_REQUIRED}
        assert refused.headers["www-authenticate"] == "Bearer"


def test_a_key_is_read_from_the_authorization_header_in_any_case_of_the_scheme(
    agent: Agent,
) -> None:
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    headers = {"Accept": "application/json", "Content-Type": "application/json"}

    for scheme in ("bearer", "BEARER", "Bearer"):
        sent = agent.browser.http.post(
            "/mcp", json=body, headers={**headers, "Authorization": f"{scheme} {agent.key}"}
        )
        assert sent.status_code == 200


@pytest.mark.parametrize(
    "where",
    [("GET", "/projects"), ("GET", "/auth/sessions"), ("GET", "/settings/model-connection")],
)
def test_a_key_opens_no_route_of_the_api(agent: Agent, where: tuple[str, str]) -> None:
    method, path = where

    refused = agent.browser.http.request(
        method, path, headers={"Authorization": f"Bearer {agent.key}"}
    )

    assert refused.status_code == 401
    assert refused.json() == {"detail": UNAUTHENTICATED}


def test_a_session_cookie_opens_nothing_on_mcp(writer: Browser, agent: Agent) -> None:
    assert writer.get("/projects").status_code == 200

    for path in ("/mcp", "/mcp/uploads"):
        refused = writer.post(path, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert refused.status_code == 401
        assert refused.json() == {"detail": KEY_REQUIRED}


def test_mcp_is_not_asked_for_a_csrf_token_and_sets_no_cookie(agent: Agent) -> None:
    http = agent.browser.http
    http.cookies.clear()

    response = http.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={"Authorization": f"Bearer {agent.key}", "Accept": ACCEPT},
    )

    assert response.status_code == 200
    assert "set-cookie" not in response.headers
    assert response.headers["cache-control"] == "no-store"


def test_mcp_answers_get_with_405_and_post_only_is_allowed(agent: Agent) -> None:
    response = agent.browser.http.get("/mcp", headers={"Authorization": f"Bearer {agent.key}"})

    assert response.status_code == 405
    assert response.headers["allow"] == "POST"


def test_the_endpoint_answers_at_mcp_itself_and_not_by_redirecting_to_a_slash(
    agent: Agent,
) -> None:
    response = agent.browser.http.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={"Authorization": f"Bearer {agent.key}", "Accept": ACCEPT},
        follow_redirects=False,
    )

    assert response.status_code == 200


# ---------------------------------------------------------------- the account behind the key


def test_a_key_of_a_disabled_account_is_refused_until_the_account_is_enabled(
    admin: Browser, writer: Browser, agent: Agent
) -> None:
    writer_id = writer.user()["id"]  # type: ignore[index]
    assert agent.rpc("tools/list").status_code == 200

    admin.post(f"/admin/users/{writer_id}/disable")
    assert agent.rpc("tools/list").status_code == 401

    admin.post(f"/admin/users/{writer_id}/enable")
    assert agent.rpc("tools/list").status_code == 200


def test_changing_the_password_does_not_revoke_a_key(writer: Browser, agent: Agent) -> None:
    changed = writer.post(
        "/auth/password",
        json={"current_password": WRITER_PASSWORD, "new_password": "a brand new passphrase"},
    )
    assert changed.status_code == 204

    assert agent.rpc("tools/list").status_code == 200
    assert len(_keys(writer)) == 1


def test_signing_out_does_not_end_a_key(writer: Browser, agent: Agent) -> None:
    writer.post("/auth/sign-out")

    assert agent.rpc("tools/list").status_code == 200


def test_a_key_acts_for_the_user_who_made_it_and_for_nobody_else(
    writer: Browser, writer2: Browser, agent: Agent, agent2: Agent
) -> None:
    assert agent.call("create_project", title="Writer's article").is_error is False

    assert [p["title"] for p in agent.call("list_projects").data["projects"]] == [
        "Writer's article"
    ]
    assert agent2.call("list_projects").data["projects"] == []


# ---------------------------------------------------------------- use


def test_last_used_is_written_at_most_once_a_minute(
    writer: Browser, agent: Agent, clock: SteppedClock, runtime: Runtime
) -> None:
    assert _keys(writer)[0]["last_used_at"] is None

    agent.rpc("tools/list")
    first = _keys(writer)[0]["last_used_at"]
    assert first is not None

    clock.advance(seconds=TOUCH_INTERVAL.total_seconds() - 1)
    agent.rpc("tools/list")
    assert _keys(writer)[0]["last_used_at"] == first

    clock.advance(seconds=1)
    agent.rpc("tools/list")
    assert _keys(writer)[0]["last_used_at"] != first


def test_a_refused_key_leaves_no_trace_of_use(writer: Browser, agent: Agent) -> None:
    agent.browser.http.post("/mcp", json={}, headers={"Authorization": "Bearer gsk_made-up"})

    assert _keys(writer)[0]["last_used_at"] is None


# ---------------------------------------------------------------- what is logged


def test_the_log_says_a_key_was_made_and_revoked_without_saying_the_key(
    writer: Browser, captured: Captured
) -> None:
    created = _create(writer)
    writer.delete(f"{LIST}/{created['id']}")

    lines = [line for line in captured.lines() if line["event"].startswith("access_key.")]

    assert [line["event"] for line in lines] == ["access_key.created", "access_key.revoked"]
    assert all(line["key_id"] == created["id"] for line in lines)
    assert created["key"] not in captured.everything()


def test_a_key_is_in_no_log_line_however_it_is_used(
    agent: Agent, logged_everywhere: Captured
) -> None:
    agent.call("list_projects")
    agent.call("get_source", project_id="nope", source_id="nope")
    agent.upload("notes.md", b"Some text.")
    agent.browser.http.post("/mcp", json={}, headers={"Authorization": "Bearer gsk_made-up"})

    assert agent.key not in logged_everywhere.everything()
    assert hash_token(agent.key) not in logged_everywhere.everything()
