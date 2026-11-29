"""The model connection over HTTP: read, save, remove, and what a response never holds."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select

from account_helpers import Browser, SteppedClock
from connection_helpers import (
    BASE_URL,
    KEY,
    KEY_UNREADABLE,
    MODEL,
    Clients,
    connection,
    form,
    lose_the_keys,
    probed,
    save,
    saved,
)
from groundscribe.app.runtime import Runtime
from groundscribe.connections.models import ConnectionTest, ModelConnection
from groundscribe.llm.endpoint import MODEL_ENDPOINTS_ENV

ROUTES = (
    ("GET", "/settings/api-types"),
    ("GET", "/settings/model-connection"),
    ("PUT", "/settings/model-connection"),
    ("DELETE", "/settings/model-connection"),
    ("POST", "/settings/model-connection/test"),
)


def _row(runtime: Runtime) -> ModelConnection:
    with runtime.read_transaction() as session:
        return session.scalars(select(ModelConnection)).one()


def _count(runtime: Runtime, model: type) -> int:
    with runtime.read_transaction() as session:
        return session.execute(select(func.count()).select_from(model)).scalar_one()


def _stored_key(runtime: Runtime) -> str | None:
    token = _row(runtime).api_key_encrypted
    return None if token is None else runtime.secrets.decrypt(token)


# ---------------------------------------------------------------- reading


def test_the_api_types_are_listed_in_declaration_order_with_a_hint_for_each(
    writer: Browser,
) -> None:
    response = writer.get("/settings/api-types")

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": "openai_compatible",
            "label": "OpenAI-compatible (Chat Completions)",
            "base_url_hint": "https://api.example.com/v1",
        },
        {
            "id": "anthropic",
            "label": "Anthropic (Messages API)",
            "base_url_hint": "https://api.anthropic.com",
        },
        {
            "id": "ollama",
            "label": "Ollama (native API)",
            "base_url_hint": "http://localhost:11434",
        },
    ]


def test_a_user_with_no_connection_is_told_so_without_an_error(writer: Browser) -> None:
    response = writer.get("/settings/model-connection")

    assert (response.status_code, response.json()) == (200, {"connection": None})


# ---------------------------------------------------------------- saving


def test_saving_creates_the_connection_and_says_only_whether_it_has_a_key(
    writer: Browser, runtime: Runtime
) -> None:
    created = saved(writer)

    assert set(created) == {
        "id",
        "name",
        "api_type",
        "base_url",
        "model",
        "has_api_key",
        "structured_output_mode",
        "streaming",
        "tested_at",
        "test_report",
        "created_at",
        "updated_at",
    }
    assert (created["name"], created["api_type"], created["base_url"], created["model"]) == (
        "My endpoint",
        "openai_compatible",
        BASE_URL,
        MODEL,
    )
    assert created["has_api_key"] is True
    assert [created[field] for field in ("structured_output_mode", "streaming", "tested_at")] == [
        None,
        None,
        None,
    ]
    assert created["test_report"] is None
    assert connection(writer) == created
    assert KEY not in "".join(response.text for response in writer.history)


def test_the_stored_key_is_encrypted_and_decrypts_to_the_key(
    writer: Browser, runtime: Runtime
) -> None:
    saved(writer)

    stored = _row(runtime).api_key_encrypted

    assert stored is not None
    assert KEY not in stored
    assert runtime.secrets.decrypt(stored) == KEY


def test_saving_again_replaces_the_one_connection(writer: Browser, runtime: Runtime) -> None:
    first = saved(writer)

    second = saved(writer, name="Local", api_type="ollama", base_url="http://localhost:11434")

    assert second["id"] == first["id"]
    assert (second["name"], second["api_type"], second["base_url"]) == (
        "Local",
        "ollama",
        "http://localhost:11434",
    )
    assert second["created_at"] == first["created_at"]
    assert _count(runtime, ModelConnection) == 1


def test_saving_trims_what_was_typed_and_drops_a_trailing_slash(writer: Browser) -> None:
    created = saved(writer, name="  My endpoint ", base_url=f" {BASE_URL}/ ", model=f" {MODEL} ")

    assert (created["name"], created["base_url"], created["model"]) == (
        "My endpoint",
        BASE_URL,
        MODEL,
    )


def test_updating_stamps_the_time_it_happened(writer: Browser, clock: SteppedClock) -> None:
    first = saved(writer)
    clock.advance(minutes=5)

    second = saved(writer, name="Renamed")

    assert second["created_at"] == first["created_at"]
    assert second["updated_at"] != first["updated_at"]


def test_a_new_key_replaces_the_stored_one(writer: Browser, runtime: Runtime) -> None:
    saved(writer)

    saved(writer, api_key="sk-test-replacement")

    assert _stored_key(runtime) == "sk-test-replacement"


@pytest.mark.parametrize("typed", [None, ""], ids=["null", "empty"])
def test_the_stored_key_is_kept_when_asked_and_none_is_typed(
    writer: Browser, runtime: Runtime, typed: str | None
) -> None:
    saved(writer)

    kept = saved(writer, api_key=typed, keep_api_key=True, name="Renamed")

    assert kept["has_api_key"] is True
    assert _stored_key(runtime) == KEY


def test_a_typed_key_wins_over_keeping_the_stored_one(writer: Browser, runtime: Runtime) -> None:
    saved(writer)

    saved(writer, api_key="sk-test-replacement", keep_api_key=True)

    assert _stored_key(runtime) == "sk-test-replacement"


@pytest.mark.parametrize("typed", [None, "", "  "], ids=["null", "empty", "blank"])
def test_no_key_and_no_keeping_removes_the_stored_key(
    writer: Browser, runtime: Runtime, typed: str | None
) -> None:
    saved(writer)

    removed = saved(writer, api_key=typed)

    assert removed["has_api_key"] is False
    assert _row(runtime).api_key_encrypted is None


def test_keeping_a_key_that_was_never_saved_is_refused_with_409(writer: Browser) -> None:
    response = save(writer, api_key=None, keep_api_key=True)

    assert response.status_code == 409
    assert "no saved connection" in response.json()["detail"]
    assert connection(writer) is None


def test_keeping_a_key_this_server_can_no_longer_read_is_refused_with_409_and_a_sentence(
    writer: Browser, runtime: Runtime, tmp_path: Path
) -> None:
    saved(writer)
    lose_the_keys(runtime, tmp_path)

    response = save(writer, api_key=None, keep_api_key=True, name="Renamed")

    assert response.status_code == 409
    assert response.json() == {"detail": KEY_UNREADABLE}
    assert (connection(writer) or {})["name"] == "My endpoint"


def test_a_key_this_server_can_no_longer_read_is_replaced_by_entering_it_again(
    writer: Browser, runtime: Runtime, tmp_path: Path
) -> None:
    saved(writer)
    lose_the_keys(runtime, tmp_path)

    saved(writer, api_key="sk-test-replacement", keep_api_key=True)

    assert _stored_key(runtime) == "sk-test-replacement"


def test_a_connection_can_be_saved_without_any_key(writer: Browser) -> None:
    created = saved(writer, api_type="ollama", base_url="http://localhost:11434", api_key=None)

    assert created["has_api_key"] is False


# ---------------------------------------------------------------- refusing


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"name": ""}, "name"),
        ({"name": "   "}, "name"),
        ({"name": "x" * 81}, "name"),
        ({"name": "two\nlines"}, "name"),
        ({"api_type": "gemini"}, "api_type"),
        ({"api_type": ""}, "api_type"),
        ({"base_url": ""}, "base_url"),
        ({"base_url": "ftp://api.example.com/v1"}, "base_url"),
        ({"base_url": "api.example.com/v1"}, "base_url"),
        ({"base_url": "https://user:secret@api.example.com/v1"}, "base_url"),
        ({"base_url": "https://api.example.com/v1?key=abc"}, "base_url"),
        ({"base_url": f"{BASE_URL}/chat/completions"}, "base_url"),
        ({"base_url": "https://api.example.com/" + "a" * 500}, "base_url"),
        ({"api_key": "sk-test\nsecond-line"}, "api_key"),
        ({"api_key": "sk-test-clé"}, "api_key"),
        ({"model": ""}, "model"),
        ({"model": "x" * 201}, "model"),
        ({"model": "example\tmodel"}, "model"),
    ],
)
def test_each_refusal_names_the_field_it_is_about(
    writer: Browser, runtime: Runtime, overrides: dict[str, Any], field: str
) -> None:
    response = save(writer, **overrides)

    assert response.status_code == 422
    body = response.json()
    assert body["field"] == field
    assert body["detail"].endswith((".", "?")) and len(body["detail"]) > 15
    assert _count(runtime, ModelConnection) == 0


def test_a_refusal_never_repeats_the_key(writer: Browser) -> None:
    refused = [
        save(writer, base_url="ftp://api.example.com", api_key=KEY),
        save(writer, api_key=f"{KEY}\nsecond-line"),
        save(writer, name="", api_key=KEY),
    ]

    assert all(response.status_code == 422 for response in refused)
    assert not any(KEY in response.text for response in refused)


def test_a_body_of_the_wrong_shape_is_422_without_echoing_it(writer: Browser) -> None:
    body = form()
    del body["model"]

    response = writer.put("/settings/model-connection", json=body)

    assert response.status_code == 422
    assert KEY not in response.text
    assert response.json()["detail"][0]["loc"] == ["body", "model"]


def test_a_loopback_address_is_refused_where_the_installation_allows_only_public_ones(
    writer: Browser, monkeypatch: pytest.MonkeyPatch, runtime: Runtime
) -> None:
    monkeypatch.setenv(MODEL_ENDPOINTS_ENV, "public")

    response = save(writer, api_type="ollama", base_url="http://127.0.0.1:11434", api_key=None)

    assert response.status_code == 422
    assert response.json()["field"] == "base_url"
    assert "public internet" in response.json()["detail"]
    assert _count(runtime, ModelConnection) == 0


def test_the_same_address_is_accepted_when_the_installation_allows_any(
    writer: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(MODEL_ENDPOINTS_ENV, raising=False)

    created = saved(writer, api_type="ollama", base_url="http://127.0.0.1:11434", api_key=None)

    assert created["base_url"] == "http://127.0.0.1:11434"


# ---------------------------------------------------------------- removing


def test_deleting_removes_the_connection_and_the_test_results(
    writer: Browser, runtime: Runtime, clients: Clients
) -> None:
    probed(writer)
    saved(writer)

    response = writer.delete("/settings/model-connection")

    assert response.status_code == 204
    assert connection(writer) is None
    assert _count(runtime, ModelConnection) == 0
    assert _count(runtime, ConnectionTest) == 0


def test_deleting_when_there_is_none_is_still_204(writer: Browser) -> None:
    assert writer.delete("/settings/model-connection").status_code == 204


def test_a_connection_can_be_saved_again_after_it_was_deleted(writer: Browser) -> None:
    saved(writer)
    writer.delete("/settings/model-connection")

    assert saved(writer, name="Again")["name"] == "Again"


# ---------------------------------------------------------------- what every response says


def test_no_response_may_be_stored_by_a_browser_or_proxy(writer: Browser, clients: Clients) -> None:
    writer.get("/settings/api-types")
    writer.get("/settings/model-connection")
    save(writer)
    writer.post("/settings/model-connection/test", json=form())
    save(writer, name="")
    writer.delete("/settings/model-connection")

    answered = [
        response for response in writer.history if response.request.url.path.startswith("/settings")
    ]
    assert len(answered) == 6
    assert {response.headers["cache-control"] for response in answered} == {"no-store"}
    assert {response.headers["x-content-type-options"] for response in answered} == {"nosniff"}


def test_a_signed_out_browser_is_refused_on_every_route(browser: Browser) -> None:
    for method, path in ROUTES:
        response = browser.request(method, path, json={})
        assert response.status_code == 401, f"{method} {path}"
        assert response.json() == {"detail": "Sign in to continue."}


def test_the_test_route_does_not_save_anything(writer: Browser, clients: Clients) -> None:
    probed(writer)

    assert connection(writer) is None


def test_a_saved_test_is_dated_when_it_was_run_not_when_it_was_saved(
    writer: Browser, clients: Clients, clock: SteppedClock
) -> None:
    result = probed(writer)
    clock.advance(minutes=10)

    created = saved(writer, test_id=result["test_id"])

    assert created["tested_at"] == "2026-03-04T12:00:00Z"
    assert created["updated_at"] == "2026-03-04T12:10:00Z"
