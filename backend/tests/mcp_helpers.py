"""What the MCP tests share: a program with an access key, and the calls it makes."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from account_helpers import Browser, ClientResponse

ACCEPT = "application/json, text/event-stream"


@dataclass(frozen=True)
class Answer:
    """What a tool call came back with."""

    is_error: bool
    #: The typed result, when the call succeeded.
    data: dict[str, Any]
    #: What a model would read: the result as text, or the sentence that says what went wrong.
    text: str


class Agent:
    """A program holding an access key, calling ``/mcp`` as an MCP client does.

    Through a browser's client, so that what it is answered is kept with the rest
    of that browser's history for the tests that read every response.
    """

    def __init__(self, browser: Browser, key: str) -> None:
        self.browser = browser
        self.key = key
        self._ids = 0

    def post(self, path: str, **kwargs: Any) -> ClientResponse:
        headers = {"Authorization": f"Bearer {self.key}", **kwargs.pop("headers", {})}
        return self.browser.post(path, headers=headers, **kwargs)

    def rpc(self, method: str, params: dict[str, Any] | None = None) -> ClientResponse:
        self._ids += 1
        body: dict[str, Any] = {"jsonrpc": "2.0", "id": self._ids, "method": method}
        if params is not None:
            body["params"] = params
        return self.post("/mcp", json=body, headers={"Accept": ACCEPT})

    def tools(self) -> list[dict[str, Any]]:
        response = self.rpc("tools/list")
        assert response.status_code == 200, response.text
        tools: list[dict[str, Any]] = response.json()["result"]["tools"]
        return tools

    def call(self, tool: str, **arguments: Any) -> Answer:
        response = self.rpc("tools/call", {"name": tool, "arguments": arguments})
        assert response.status_code == 200, response.text
        result = response.json()["result"]
        return Answer(
            is_error=result["isError"],
            data=result.get("structuredContent") or {},
            text="".join(block["text"] for block in result["content"]),
        )

    def upload(self, file_name: str, data: bytes) -> ClientResponse:
        return self.post("/mcp/uploads", files={"file": (file_name, data)})


def make_key(browser: Browser, name: str = "laptop") -> str:
    """A new access key for the user ``browser`` is signed in as."""
    response = browser.post("/settings/access-keys", json={"name": name})
    assert response.status_code == 201, response.text
    return str(response.json()["key"])


@contextmanager
def serving(browser: Browser) -> Iterator[Browser]:
    """``browser`` with its application's lifespan running, which is what runs the MCP server.

    One browser per application at a time: the server can be run only once, and its
    tasks belong to the loop of the client that started them.
    """
    with browser.http:
        yield browser


__all__ = ["ACCEPT", "Agent", "Answer", "make_key", "serving"]
