"""What the connection tests share: a scripted endpoint, and the routes as a form calls them."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select

from account_helpers import Browser, ClientResponse
from groundscribe.app.runtime import Runtime
from groundscribe.connections.models import ModelConnection
from groundscribe.llm.endpoint import EndpointPolicy
from groundscribe.llm.factory import ApiType, build_client
from groundscribe.llm.protocol import LLMClient
from groundscribe.privacy.encryption import KeyFileStore, SecretBox

KEY = "sk-test-0123456789abcdef"
BASE_URL = "https://api.example.com/v1"
MODEL = "example-model"
VALID = '{"answer": true, "confidence": "high"}'

Handler = Callable[[httpx.Request], httpx.Response]


def working_endpoint(request: httpx.Request) -> httpx.Response:
    """A Chat Completions endpoint that does everything a test asks of it."""
    if request.method == "GET":
        return httpx.Response(200, json={"data": [{"id": MODEL}, {"id": "other-model"}]})
    body = json.loads(request.content)
    if body.get("stream"):
        frames = [
            {"choices": [{"delta": {"content": "rea"}}]},
            {"choices": [{"delta": {"content": "dy"}, "finish_reason": "stop"}]},
        ]
        lines = [f"data: {json.dumps(frame)}" for frame in frames]
        return httpx.Response(200, text="\n".join([*lines, "data: [DONE]", ""]))
    text = VALID if "response_format" in body else "ready"
    return httpx.Response(
        200, json={"choices": [{"message": {"content": text}, "finish_reason": "stop"}]}
    )


def refusing(status: int, message: str) -> Handler:
    """An endpoint that answers every request with an error, quoting what it was sent."""
    return lambda request: httpx.Response(status, json={"error": {"message": message}})


def unreachable(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError(f"All connection attempts failed for {request.url}", request=request)


def not_an_answer(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, text=f"<html>Welcome. Your key is {KEY}</html>")


@dataclass(frozen=True)
class Built:
    """One client the routes asked for."""

    api_type: ApiType
    base_url: str
    model: str
    api_key: str | None


class Clients:
    """The client builder a route is handed in a test.

    The model layer's own factory over a scripted endpoint, so what the routes
    get is a real client, with its error handling, and no request leaves the
    process.
    """

    def __init__(self, handler: Handler = working_endpoint) -> None:
        self.handler = handler
        self.built: list[Built] = []
        self.requests: list[httpx.Request] = []

    def __call__(
        self, api_type: ApiType, *, base_url: str, model: str, api_key: str | None
    ) -> LLMClient:
        self.built.append(Built(api_type, base_url, model, api_key))
        return build_client(
            api_type,
            base_url=base_url,
            model=model,
            api_key=api_key,
            transport=httpx.MockTransport(self._answer),
            endpoints=EndpointPolicy.ANY,
        )

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.handler(request)


def never_built(api_type: ApiType, *, base_url: str, model: str, api_key: str | None) -> LLMClient:
    raise AssertionError("a client was built, and so an endpoint could have been contacted")


def form(**overrides: Any) -> dict[str, Any]:
    """A body the save route accepts."""
    body: dict[str, Any] = {
        "name": "My endpoint",
        "api_type": "openai_compatible",
        "base_url": BASE_URL,
        "api_key": KEY,
        "keep_api_key": False,
        "model": MODEL,
        "test_id": None,
    }
    return body | overrides


def probe_body(**overrides: Any) -> dict[str, Any]:
    """A body the test route accepts."""
    return {key: value for key, value in form(**overrides).items() if key != "test_id"}


def save(browser: Browser, **overrides: Any) -> ClientResponse:
    return browser.put("/settings/model-connection", json=form(**overrides))


def saved(browser: Browser, **overrides: Any) -> dict[str, Any]:
    """A save that must succeed."""
    response = save(browser, **overrides)
    assert response.status_code == 200, response.text
    return dict(response.json())


def run_test(browser: Browser, **overrides: Any) -> ClientResponse:
    return browser.post("/settings/model-connection/test", json=probe_body(**overrides))


def probed(browser: Browser, **overrides: Any) -> dict[str, Any]:
    """A test that must succeed."""
    response = run_test(browser, **overrides)
    assert response.status_code == 200, response.text
    return dict(response.json())


def connection(browser: Browser) -> dict[str, Any] | None:
    response = browser.get("/settings/model-connection")
    assert response.status_code == 200, response.text
    found: dict[str, Any] | None = response.json()["connection"]
    return found


def lose_the_keys(runtime: Runtime, directory: Path) -> None:
    """Leave the saved key encrypted with keys this installation does not hold.

    What a lost or replaced keys directory does to every key already saved.
    """
    other = SecretBox(KeyFileStore(directory / "other-keys", name="secrets"))
    with runtime.transaction() as session:
        row = session.scalars(select(ModelConnection)).one()
        row.api_key_encrypted = other.encrypt(KEY)


KEY_UNREADABLE = (
    "The saved key can no longer be read on this server. Enter the key again in Settings."
)


__all__ = [
    "BASE_URL",
    "KEY",
    "KEY_UNREADABLE",
    "MODEL",
    "VALID",
    "Built",
    "Clients",
    "Handler",
    "connection",
    "form",
    "lose_the_keys",
    "never_built",
    "not_an_answer",
    "probe_body",
    "probed",
    "refusing",
    "run_test",
    "save",
    "saved",
    "unreachable",
    "working_endpoint",
]
