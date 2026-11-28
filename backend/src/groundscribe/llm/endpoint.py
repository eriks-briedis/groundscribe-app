"""The rules every model client applies to an address a person typed in.

A base URL here is arbitrary user input pointing at an arbitrary server, so the
same few precautions have to hold whichever dialect is spoken to it. They live
in one module precisely because they are *not* dialect: how a schema is
enforced differs per adapter and stays there, while "never follow a redirect"
and "never let the key into an error message" must not be able to differ.

- **Only ``http`` and ``https``**, with a host, and with no credentials, query
  or fragment in the URL. A key belongs in the key field, where it is stored
  encrypted and scrubbed from diagnostics; one embedded in a URL is neither.
- **No redirects.** A redirect would send the prompt, and the key, to an
  address nobody entered. A 3xx answer is reported as a failure instead.
- **Bounded waits.** Connecting has its own short limit, so a wrong address is
  reported in seconds rather than after the whole generation timeout.
- **Nothing from the process environment.** Proxy and certificate variables
  are not read (``trust_env=False``): they could route a prompt and a key
  through a host nobody entered.
- **Whatever the endpoint says is untrusted text.** It is cut to a fixed length
  and has the key removed, in every spelling it might be echoed in, before it
  may enter an exception message. So are the credentials in any URL it names.
"""

from __future__ import annotations

import json
import re
import socket
import ssl
from collections.abc import Sequence
from typing import Final
from urllib.parse import quote, quote_plus, urlsplit

import httpx

from groundscribe.llm.errors import LLMNetworkError, LLMTimeoutError, NetworkFailure

#: How long establishing a connection may take, whatever the read timeout is.
CONNECT_TIMEOUT_SECONDS: Final = 10.0

#: How much of an endpoint's own words may enter an exception message.
MAX_ERROR_DETAIL: Final = 300

#: What stands where a key was.
REDACTED_KEY: Final = "[REDACTED:api_key]"

_SCHEMES: Final = frozenset({"http", "https"})


class EndpointValidationError(ValueError):
    """A base URL, key or model that cannot be used as entered.

    The message is written for the person who typed the value: it says what is
    wrong and what to enter instead, and never echoes a credential back.
    """


def validate_base_url(url: str, *, full_path_suffixes: Sequence[str] = ()) -> str:
    """The base URL as it will be called: validated, without a trailing slash.

    ``full_path_suffixes`` are the request paths the calling client appends
    itself; a URL that already ends in one is the full request address rather
    than the base, and is refused with a message that says so.
    """
    cleaned = url.strip()
    if not cleaned:
        raise EndpointValidationError("Enter the base URL of the endpoint.")
    if any(character.isspace() or not character.isprintable() for character in cleaned):
        raise EndpointValidationError(
            "The base URL contains a space, a line break or another character it cannot have."
        )
    try:
        parts = urlsplit(cleaned)
        # Reading the port is what validates it; the value itself is not needed.
        _ = parts.port
    except ValueError:
        raise EndpointValidationError("The base URL is not a valid URL.") from None
    if parts.scheme.lower() not in _SCHEMES:
        raise EndpointValidationError(
            "The base URL must start with http:// or https://, "
            "for example https://api.example.com/v1."
        )
    if not parts.hostname:
        raise EndpointValidationError("The base URL has no host name.")
    if parts.username is not None or parts.password is not None:
        raise EndpointValidationError(
            "The base URL must not contain a user name or password. "
            "Enter the key in the API key field instead."
        )
    if parts.query or parts.fragment:
        raise EndpointValidationError("The base URL must not contain a query string or a fragment.")
    try:
        # The transport's own reading of it, so that nothing it would refuse
        # later gets past here and surfaces as a raw exception mid-call.
        httpx.URL(cleaned)
    except (httpx.InvalidURL, UnicodeError):
        raise EndpointValidationError("The base URL is not a valid URL.") from None
    normalised = cleaned.rstrip("/")
    for suffix in full_path_suffixes:
        if normalised.lower().endswith(suffix):
            raise EndpointValidationError(
                f"Enter the base URL only, without {suffix} at the end: it is added for you."
            )
    return normalised


def validate_api_key(api_key: str | None) -> str:
    """The key as it will be sent, or ``""`` for an endpoint that needs none.

    A key travels in a header, so it has to be printable ASCII. One with a line
    break or an accented character in it is almost always a paste accident, and
    is refused here in a sentence rather than later as an encoding error from
    the transport. The key itself is never echoed.
    """
    key = (api_key or "").strip()
    if key and not (key.isascii() and key.isprintable()):
        raise EndpointValidationError(
            "The API key contains a line break or another character it cannot have. "
            "Paste it again as a single line."
        )
    return key


def without_suffix(base_url: str, suffix: str) -> str:
    """``base_url`` with one trailing ``suffix`` removed, if it ends in it.

    For the dialects whose version segment is part of the request path rather
    than of the base, so that both spellings a person might enter reach the same
    address.
    """
    if base_url.lower().endswith(suffix):
        return base_url[: -len(suffix)].rstrip("/")
    return base_url


def http_timeout(total_seconds: float) -> httpx.Timeout:
    """Connect and read limits for one call.

    ``total_seconds`` bounds each wait for the endpoint to send something;
    connecting is held to the shorter of that and
    :data:`CONNECT_TIMEOUT_SECONDS`.
    """
    return httpx.Timeout(total_seconds, connect=min(total_seconds, CONNECT_TIMEOUT_SECONDS))


def scrub(text: str, key: str) -> str:
    """``text`` with the key removed.

    Nobody puts a key in an error message on purpose: it arrives inside whatever
    the endpoint echoed back, and from there it reaches a log, a stored record
    and a job row.
    """
    if not key:
        return text
    for spelling in _spellings(key):
        text = text.replace(spelling, REDACTED_KEY)
    return text


def _spellings(key: str) -> list[str]:
    """Every form a key is echoed back in: raw, JSON-escaped and URL-escaped.

    An endpoint that quotes the request it refused quotes it as JSON or as a
    URL, and a key with a quote, a slash or a plus sign in it then no longer
    matches itself. Longest first, so no spelling is half-replaced by a shorter
    one it contains.
    """
    spellings = {key, json.dumps(key)[1:-1], quote(key, safe=""), quote_plus(key)}
    return sorted(spellings, key=len, reverse=True)


#: The ``user:password@`` part of any URL, wherever it appears in a text.
_USERINFO: Final = re.compile(r"(?<=://)[^/\s@]+@")


def without_userinfo(text: str) -> str:
    """``text`` with the credentials removed from every URL in it."""
    return _USERINFO.sub("", text)


def safe_detail(text: str, key: str) -> str:
    """An endpoint's own words, made fit to appear in an exception message.

    Scrubbed *before* it is cut, so a key that straddles the cut cannot survive
    as a recognisable fragment.
    """
    cleaned = " ".join(without_userinfo(scrub(text, key)).split())
    if len(cleaned) <= MAX_ERROR_DETAIL:
        return cleaned
    return f"{cleaned[:MAX_ERROR_DETAIL]}… [truncated]"


_DNS_HINTS: Final = ("name or service not known", "nodename nor servname", "getaddrinfo")
_TLS_HINTS: Final = ("certificate", "ssl", "tls")


def network_failure(exc: BaseException) -> NetworkFailure:
    """Which kind of "could not reach it" this was.

    Read off the exception chain first, since that is exact, and off the message
    second, since some transports flatten the chain into text.
    """
    seen: BaseException | None = exc
    while seen is not None:
        if isinstance(seen, ssl.SSLError):
            return "tls"
        if isinstance(seen, socket.gaierror):
            return "dns"
        seen = seen.__cause__ or seen.__context__
    message = str(exc).lower()
    if any(hint in message for hint in _DNS_HINTS):
        return "dns"
    if any(hint in message for hint in _TLS_HINTS):
        return "tls"
    if isinstance(exc, httpx.ConnectError):
        return "connect"
    return "other"


def transport_failure(
    exc: httpx.HTTPError, *, label: str, key: str = ""
) -> LLMTimeoutError | LLMNetworkError:
    """The typed failure for a call that produced no HTTP answer at all."""
    detail = safe_detail(str(exc) or type(exc).__name__, key)
    if isinstance(exc, httpx.ConnectTimeout | httpx.PoolTimeout):
        # No request was sent, so this is "could not reach it", not "it may
        # have run": the difference decides how freely it may be retried.
        return LLMNetworkError(f"{label} could not be connected to: {detail}", reason="connect")
    if isinstance(exc, httpx.TimeoutException):
        return LLMTimeoutError(f"{label} timed out: {detail}")
    return LLMNetworkError(f"{label} unreachable: {detail}", reason=network_failure(exc))


def retry_after_seconds(response: httpx.Response) -> float | None:
    """The ``retry-after`` header as seconds, when it is a plain number.

    The HTTP-date form is left unread: turning it into a wait needs the server's
    clock, and a wrong wait is worse than none.
    """
    raw = response.headers.get("retry-after", "").strip()
    try:
        seconds = float(raw)
    except ValueError:
        return None
    return seconds if seconds >= 0 else None


def redirect_target(response: httpx.Response) -> str | None:
    """Where a 3xx answer points, or ``None`` if the answer is not a redirect."""
    if not 300 <= response.status_code < 400:
        return None
    return str(response.headers.get("location") or "an unnamed address")


__all__ = [
    "CONNECT_TIMEOUT_SECONDS",
    "MAX_ERROR_DETAIL",
    "REDACTED_KEY",
    "EndpointValidationError",
    "http_timeout",
    "network_failure",
    "redirect_target",
    "retry_after_seconds",
    "safe_detail",
    "scrub",
    "transport_failure",
    "validate_api_key",
    "validate_base_url",
    "without_suffix",
    "without_userinfo",
]
