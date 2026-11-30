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
- **Where it may point is the installation's decision.** An address is
  checked syntactically by :func:`validate_base_url`, and against the
  installation's :class:`EndpointPolicy` by :func:`check_endpoint_allowed`.
- **Whatever the endpoint says is untrusted text.** It is cut to a fixed length
  and has the key removed, in every spelling it might be echoed in, before it
  may enter an exception message. So are the credentials in any URL it names.
"""

from __future__ import annotations

import base64
import ipaddress
import json
import os
import re
import socket
import ssl
from collections.abc import Callable, Mapping, Sequence
from enum import StrEnum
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

#: The setting that decides where a model endpoint may be.
MODEL_ENDPOINTS_ENV: Final = "GROUNDSCRIBE_MODEL_ENDPOINTS"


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


class EndpointPolicy(StrEnum):
    """Where this installation lets a person point a model connection.

    The server makes the request, so an address a person chooses is an address
    the server reaches: on its own machine, or inside its own network.
    """

    #: Any address. Installations commonly run a model on the same machine or
    #: network, so this is what an installation gets unless it says otherwise.
    ANY = "any"
    #: Only addresses on the public internet.
    PUBLIC = "public"

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> EndpointPolicy:
        """The installation's setting, ``any`` when it names none.

        A value that is neither is a refusal to start, not ``any``: an operator
        who typed ``private`` and got no restriction would never know.
        """
        source = os.environ if environ is None else environ
        raw = source.get(MODEL_ENDPOINTS_ENV, "").strip().lower()
        if not raw:
            return cls.ANY
        try:
            return cls(raw)
        except ValueError:
            raise ValueError(
                f"{MODEL_ENDPOINTS_ENV} must be 'any' or 'public', not {raw!r}"
            ) from None


#: Every address a host name answers to, as text.
Resolver = Callable[[str, int], Sequence[str]]


def _resolve(host: str, port: int) -> list[str]:
    """What the system's resolver says ``host`` is, for a stream connection.

    Numeric spellings of an address (``2130706433``, ``0x7f.1``) are resolved by
    the same call, so they are judged as the address they mean.
    """
    return [str(info[4][0]) for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


def check_endpoint_allowed(
    url: str, policy: EndpointPolicy, *, resolve: Resolver = _resolve
) -> None:
    """Refuse ``url`` if the policy does not let this server connect to it.

    ``url`` has been through :func:`validate_base_url`. Under
    :attr:`EndpointPolicy.ANY` nothing is checked. Under
    :attr:`EndpointPolicy.PUBLIC` the host is resolved and **every** address it
    answers to has to be public: loopback, private, link-local, unique-local,
    unspecified, shared (carrier-grade) and every other range that is not
    globally reachable are refused, for IPv4 and IPv6. An IPv6 address that
    carries an IPv4 one (IPv4-mapped, IPv4-compatible, NAT64, 6to4, Teredo) is
    judged as that IPv4 address.

    The limit of this check: the client resolves the name again when it
    connects, so a host whose answer changes between the two (a DNS rebinding
    with a short lifetime) is not caught. Closing that needs the check made on
    the address actually connected to, in a transport of our own; refusing when
    *any* address is non-public is what a check made beforehand can do. It
    blocks, as name resolution does, so a caller in an event loop runs it in a
    thread.
    """
    if policy is EndpointPolicy.ANY:
        return
    parts = urlsplit(url)
    host = parts.hostname or ""
    port = parts.port or (443 if parts.scheme.lower() == "https" else 80)
    try:
        addresses = resolve(host, port)
    except OSError:
        raise EndpointValidationError(
            "The host name in the base URL could not be found. Check it for typing mistakes."
        ) from None
    if not addresses or any(not _is_public(address) for address in addresses):
        raise EndpointValidationError(
            "This installation only connects to model endpoints on the public internet, "
            f"and {host} is not one. Ask whoever runs it, or use an address that is."
        )


#: Ranges an IPv6 address is read through, to the IPv4 address it carries.
_IPV4_COMPATIBLE: Final = ipaddress.IPv6Network("::/96")
_NAT64: Final = ipaddress.IPv6Network("64:ff9b::/96")

#: Refused outright: a translator for the local network, which carries no
#: address of the public internet; the deprecated site-local range; and the
#: deprecated anycast address of 6to4 relays, which hands traffic to whoever
#: announces it.
_NAT64_LOCAL: Final = ipaddress.IPv6Network("64:ff9b:1::/48")
_SITE_LOCAL: Final = ipaddress.IPv6Network("fec0::/10")
_6TO4_RELAYS: Final = ipaddress.IPv4Network("192.88.99.0/24")


def _is_public(address: str) -> bool:
    """Whether ``address`` is reachable from anywhere on the internet.

    An IPv6 address that only carries an IPv4 one (IPv4-mapped, IPv4-compatible,
    NAT64, 6to4, Teredo) is judged as the IPv4 address it carries: wrapping
    ``127.0.0.1`` in one of them does not make it public.
    """
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip in _NAT64_LOCAL or ip in _SITE_LOCAL:
            return False
        embedded = _embedded_ipv4(ip)
        if embedded is None:
            return ip.is_global and not ip.is_multicast
        ip = embedded
    return ip.is_global and not ip.is_multicast and ip not in _6TO4_RELAYS


def _embedded_ipv4(ip: ipaddress.IPv6Address) -> ipaddress.IPv4Address | None:
    """The IPv4 address ``ip`` carries, or ``None`` if it is an ordinary IPv6 one."""
    if ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    if ip.sixtofour is not None:
        return ip.sixtofour
    if ip.teredo is not None:
        # The client's own address; the other half is the Teredo server's.
        return ip.teredo[1]
    if ip in _IPV4_COMPATIBLE or ip in _NAT64:
        return ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    return None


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
    for spelling in spellings(key):
        text = text.replace(spelling, REDACTED_KEY)
    return text


def spellings(key: str) -> list[str]:
    """Every form a key is echoed back in: raw, JSON-escaped, URL-escaped and base64.

    An endpoint that quotes the request it refused quotes it as JSON or as a
    URL, and a key with a quote, a slash or a plus sign in it then no longer
    matches itself. A proxy that keeps a log of the credentials it was sent shows
    them in base64, as the key or as the whole header. Longest first, so no
    spelling is half-replaced by a shorter one it contains. A connection with no key has
    none.
    """
    if not key:
        return []
    forms = {
        key,
        json.dumps(key)[1:-1],
        quote(key, safe=""),
        quote_plus(key),
        *_base64_of(key),
        *_base64_of(f"Bearer {key}"),
    }
    return sorted(forms, key=len, reverse=True)


def _base64_of(text: str) -> list[str]:
    """``text`` in both base64 alphabets, without the padding that a quoting may cut off."""
    raw = text.encode()
    return [
        base64.b64encode(raw).decode().rstrip("="),
        base64.urlsafe_b64encode(raw).decode().rstrip("="),
    ]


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
    "MODEL_ENDPOINTS_ENV",
    "REDACTED_KEY",
    "EndpointPolicy",
    "EndpointValidationError",
    "Resolver",
    "check_endpoint_allowed",
    "http_timeout",
    "network_failure",
    "redirect_target",
    "retry_after_seconds",
    "safe_detail",
    "scrub",
    "spellings",
    "transport_failure",
    "validate_api_key",
    "validate_base_url",
    "without_suffix",
    "without_userinfo",
]
