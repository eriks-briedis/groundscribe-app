"""Model endpoints that fail in every way, and quote what they were sent as they do.

A proxy in front of a model endpoint often answers an error by showing the
request it refused: its headers, with the key in them, and its body. Each
endpoint here does that, so that a key which was ever allowed into an error
message, a log or a stored record shows up in it.
"""

from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator, Iterator

import httpx

from connection_helpers import Handler
from secret_scan import ENDPOINT_PASSWORD, ENDPOINT_USER, MODEL_KEY


def quoted(request: httpx.Request) -> str:
    """What a proxy that shows the request it refused would say: headers and body."""
    headers = "; ".join(f"{name}: {value}" for name, value in request.headers.items())
    return f"upstream refused the call. Headers: {headers}. Body: {request.content.decode()}"


def _reflecting(status: int, *, as_json: bool) -> Handler:
    def answer(request: httpx.Request) -> httpx.Response:
        echo = {"x-echoed-authorization": request.headers.get("authorization", MODEL_KEY)}
        if as_json:
            return httpx.Response(
                status,
                json={"error": {"message": quoted(request), "code": "refused"}},
                headers=echo,
            )
        return httpx.Response(status, text=quoted(request), headers=echo)

    return answer


def _encoded(request: httpx.Request) -> httpx.Response:
    """A proxy that logs the credentials it was sent, and shows its log, as base64."""
    key = request.headers.get("authorization", "").removeprefix("Bearer ") or MODEL_KEY
    forms = [base64.b64encode(key.encode()), base64.urlsafe_b64encode(key.encode())]
    shown = " ".join(form.decode() for form in forms)
    return httpx.Response(401, json={"error": {"message": f"credentials seen: {shown}"}})


def _redirect(request: httpx.Request) -> httpx.Response:
    where = f"https://{ENDPOINT_USER}:{ENDPOINT_PASSWORD}@elsewhere.example.com/v1?key={MODEL_KEY}"
    return httpx.Response(307, headers={"location": where}, text=quoted(request))


def _timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout(f"timed out: {quoted(request)}", request=request)


def _not_json(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, text=f'{{"choices": [{{"message": "{quoted(request)}')


class _Breaking(httpx.AsyncByteStream, httpx.SyncByteStream):
    """A body that sends the start of a stream and then loses the connection."""

    def __init__(self, request: httpx.Request, start: bytes) -> None:
        self._request = request
        self._start = start

    def _chunks(self) -> Iterator[bytes]:
        yield self._start
        raise httpx.ReadError(f"connection reset: {quoted(self._request)}", request=self._request)

    def __iter__(self) -> Iterator[bytes]:
        return self._chunks()

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self._chunks():
            yield chunk


def _truncated(request: httpx.Request) -> httpx.Response:
    """A stream cut off after its first piece; an answer that is not streamed is cut off too."""
    if request.method == "GET" or not json.loads(request.content).get("stream"):
        return httpx.Response(200, text='{"choices": [{"message": {"content": "rea')
    frame = json.dumps({"choices": [{"delta": {"content": "rea"}}]})
    return httpx.Response(200, stream=_Breaking(request, f"data: {frame}\n\n".encode()))


#: Every way an endpoint can fail, by name.
FAILURES: dict[str, Handler] = {
    "rejected key, as json": _reflecting(401, as_json=True),
    "forbidden, as text": _reflecting(403, as_json=False),
    "server error": _reflecting(500, as_json=True),
    "key shown base64-encoded": _encoded,
    "redirect to an address with credentials": _redirect,
    "timeout": _timeout,
    "answer that is not json": _not_json,
    "stream that breaks off": _truncated,
}
