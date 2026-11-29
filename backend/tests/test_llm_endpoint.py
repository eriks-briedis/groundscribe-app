"""The precautions owed to an address somebody typed in."""

from __future__ import annotations

import ipaddress
import socket
import ssl
from collections.abc import Callable

import httpx
import pytest

from groundscribe.llm.endpoint import (
    CONNECT_TIMEOUT_SECONDS,
    MAX_ERROR_DETAIL,
    MODEL_ENDPOINTS_ENV,
    REDACTED_KEY,
    EndpointPolicy,
    EndpointValidationError,
    check_endpoint_allowed,
    http_timeout,
    network_failure,
    redirect_target,
    retry_after_seconds,
    safe_detail,
    scrub,
    transport_failure,
    validate_base_url,
    without_suffix,
)
from groundscribe.llm.errors import LLMError, LLMNetworkError, LLMTimeoutError
from groundscribe.llm.factory import build_client
from groundscribe.llm.protocol import LLMRequest

KEY = "sk-test-0123456789abcdef"


@pytest.mark.parametrize(
    ("entered", "used"),
    [
        ("https://api.example.com/v1", "https://api.example.com/v1"),
        ("https://api.example.com/v1/", "https://api.example.com/v1"),
        ("  http://localhost:11434//  ", "http://localhost:11434"),
        ("HTTPS://api.example.com", "HTTPS://api.example.com"),
    ],
)
def test_a_base_url_is_used_as_entered_minus_trailing_slashes(entered: str, used: str) -> None:
    assert validate_base_url(entered) == used


@pytest.mark.parametrize(
    ("entered", "says"),
    [
        ("", "Enter the base URL"),
        ("   ", "Enter the base URL"),
        ("api.example.com/v1", "http:// or https://"),
        ("ftp://api.example.com", "http:// or https://"),
        ("file:///etc/hosts", "http:// or https://"),
        ("https:///v1", "no host name"),
        ("https://user:secret@api.example.com/v1", "user name or password"),
        ("https://token@api.example.com/v1", "user name or password"),
        ("https://api.example.com/v1?key=abc", "query string"),
        ("https://api.example.com/v1#frag", "query string"),
        ("https://api.example.com:notaport/v1", "not a valid URL"),
        ("https://\u0338a.example.com/v1", "not a valid URL"),
        ("https://api.example.com/v1\r\nhost: other.example.com", "character it cannot have"),
        ("https://api.exa mple.com/v1", "character it cannot have"),
    ],
)
def test_an_unusable_base_url_is_refused_with_a_reason(entered: str, says: str) -> None:
    with pytest.raises(EndpointValidationError, match=says):
        validate_base_url(entered)


def test_a_refusal_never_echoes_credentials_from_the_url() -> None:
    with pytest.raises(EndpointValidationError) as raised:
        validate_base_url(f"https://user:{KEY}@api.example.com/v1")

    assert KEY not in str(raised.value)


def test_a_full_request_address_is_not_a_base_url() -> None:
    with pytest.raises(EndpointValidationError, match="without /chat/completions"):
        validate_base_url(
            "https://api.example.com/v1/chat/completions/",
            full_path_suffixes=("/chat/completions",),
        )


def test_a_version_segment_is_removed_only_from_the_end() -> None:
    assert without_suffix("https://api.example.com/v1", "/v1") == "https://api.example.com"
    assert without_suffix("https://api.example.com/V1", "/v1") == "https://api.example.com"
    assert without_suffix("https://api.example.com/v1/x", "/v1") == "https://api.example.com/v1/x"


def test_connecting_is_held_to_a_shorter_limit_than_reading() -> None:
    patient = http_timeout(600.0)
    assert patient.connect == CONNECT_TIMEOUT_SECONDS
    assert patient.read == 600.0

    brief = http_timeout(2.0)
    assert brief.connect == 2.0


def test_the_key_is_removed_before_the_text_is_cut() -> None:
    echoed = "x" * (MAX_ERROR_DETAIL - 5) + KEY + " and more"

    detail = safe_detail(echoed, KEY)

    assert KEY not in detail
    assert KEY[:8] not in detail
    assert detail.endswith("[truncated]")
    assert len(detail) < MAX_ERROR_DETAIL + 20


def test_a_short_detail_is_kept_whole_on_one_line() -> None:
    assert safe_detail("bad\n  request", KEY) == "bad request"
    assert scrub(f"key {KEY}", KEY) == f"key {REDACTED_KEY}"
    assert scrub("nothing to hide", "") == "nothing to hide"


def _chained(cause: BaseException) -> httpx.ConnectError:
    error = httpx.ConnectError("connection failed")
    error.__cause__ = cause
    return error


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (_chained(socket.gaierror(-2, "Name or service not known")), "dns"),
        (_chained(ssl.SSLCertVerificationError("self-signed certificate")), "tls"),
        (httpx.ConnectError("[Errno -2] Name or service not known"), "dns"),
        (httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed"), "tls"),
        (httpx.ConnectError("All connection attempts failed"), "connect"),
        (httpx.ReadError("connection reset"), "other"),
    ],
)
def test_a_network_failure_is_told_apart_by_cause(error: httpx.HTTPError, reason: str) -> None:
    assert network_failure(error) == reason

    typed = transport_failure(error, label="client", key=KEY)
    assert isinstance(typed, LLMNetworkError)
    assert typed.reason == reason


def test_a_timeout_is_not_a_network_failure() -> None:
    typed = transport_failure(httpx.ReadTimeout(f"slow {KEY}"), label="client", key=KEY)

    assert isinstance(typed, LLMTimeoutError)
    assert KEY not in str(typed)


def test_an_error_without_a_message_still_says_what_it_was() -> None:
    assert "ConnectError" in str(transport_failure(httpx.ConnectError(""), label="client"))


@pytest.mark.parametrize(
    ("header", "seconds"),
    [("12", 12.0), ("0.5", 0.5), ("", None), ("Wed, 21 Oct 2026 07:28:00 GMT", None), ("-3", None)],
)
def test_retry_after_is_read_only_as_a_number(header: str, seconds: float | None) -> None:
    response = httpx.Response(429, headers={"retry-after": header} if header else {})

    assert retry_after_seconds(response) == seconds


def test_only_a_3xx_answer_is_a_redirect() -> None:
    moved = httpx.Response(302, headers={"location": "https://elsewhere.example.com/v1"})

    assert redirect_target(moved) == "https://elsewhere.example.com/v1"
    assert redirect_target(httpx.Response(307)) == "an unnamed address"
    assert redirect_target(httpx.Response(200)) is None
    assert redirect_target(httpx.Response(404)) is None


# ---------------------------------------------------------------- where an endpoint may be

PUBLIC = EndpointPolicy.PUBLIC


def _teredo(*, client: str) -> str:
    """A Teredo address (``2001::/32``) for a client; the server in it is public."""
    server = int(ipaddress.IPv4Address("93.184.216.34"))
    obscured = int(ipaddress.IPv4Address(client)) ^ 0xFFFFFFFF
    return str(ipaddress.IPv6Address((0x2001 << 112) | (server << 64) | obscured))


NOT_PUBLIC = [
    "http://127.0.0.1:11434",
    "http://127.1",
    "http://10.0.0.5/v1",
    "http://172.16.0.1/v1",
    "http://172.31.255.254/v1",
    "http://192.168.1.20:8080",
    "http://169.254.169.254/latest",
    "http://0.0.0.0:8000",
    "http://100.64.0.1/v1",
    "http://[::1]:11434",
    "http://[::]/v1",
    "http://[fe80::1]/v1",
    "http://[fd12:3456::1]/v1",
    "http://[fc00::1]/v1",
    "http://[::ffff:127.0.0.1]/v1",
    "http://[::ffff:10.0.0.1]/v1",
    # An IPv4 address carried inside an IPv6 one is judged as the IPv4 address.
    "http://[::7f00:1]/v1",
    "http://[::a00:1]/v1",
    "http://[64:ff9b::7f00:1]/v1",
    "http://[64:ff9b::a00:1]/v1",
    "http://[2002:7f00:1::1]/v1",
    "http://[2002:c0a8:101::1]/v1",
    f"http://[{_teredo(client='10.0.0.1')}]/v1",
    f"http://[{_teredo(client='127.0.0.1')}]/v1",
    # Ranges that are refused outright.
    "http://[64:ff9b:1::1]/v1",
    "http://[64:ff9b:1:ffff::8.8.8.8]/v1",
    "http://[fec0::1]/v1",
    "http://[feff::1]/v1",
    "http://192.88.99.1/v1",
    "http://192.88.99.254/v1",
    "http://2130706433/v1",
    "http://0x7f.0.0.1/v1",
    "http://localhost:11434",
    "http://224.0.0.1/v1",
]

PUBLIC_ADDRESSES = [
    "https://93.184.216.34/v1",
    "https://8.8.8.8",
    "https://[2606:4700:4700::1111]/v1",
    "https://[::ffff:8.8.8.8]/v1",
    "https://[64:ff9b::808:808]/v1",
    "https://[2002:808:808::1]/v1",
    f"https://[{_teredo(client='8.8.8.8')}]/v1",
]


def _names(answers: dict[str, list[str]]) -> Callable[[str, int], list[str]]:
    def resolve(host: str, port: int) -> list[str]:
        if host not in answers:
            raise socket.gaierror("no such host")
        return answers[host]

    return resolve


def _nobody_asks(host: str, port: int) -> list[str]:
    raise AssertionError("an installation that allows any address resolves nothing")


def test_any_address_is_the_default_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(MODEL_ENDPOINTS_ENV, raising=False)

    assert EndpointPolicy.from_env() is EndpointPolicy.ANY
    assert EndpointPolicy.from_env({}) is EndpointPolicy.ANY
    assert EndpointPolicy.from_env({MODEL_ENDPOINTS_ENV: "  "}) is EndpointPolicy.ANY


@pytest.mark.parametrize(
    ("value", "policy"),
    [
        ("any", EndpointPolicy.ANY),
        ("public", PUBLIC),
        (" Public ", PUBLIC),
        ("ANY", EndpointPolicy.ANY),
    ],
)
def test_the_setting_names_a_policy(value: str, policy: EndpointPolicy) -> None:
    assert EndpointPolicy.from_env({MODEL_ENDPOINTS_ENV: value}) is policy


def test_a_setting_that_names_no_policy_is_refused_not_ignored() -> None:
    with pytest.raises(ValueError, match="GROUNDSCRIBE_MODEL_ENDPOINTS must be 'any' or 'public'"):
        EndpointPolicy.from_env({MODEL_ENDPOINTS_ENV: "private"})


@pytest.mark.parametrize("url", [*NOT_PUBLIC, *PUBLIC_ADDRESSES, "http://nowhere.invalid"])
def test_under_any_every_address_is_allowed_and_nothing_is_resolved(url: str) -> None:
    check_endpoint_allowed(url, EndpointPolicy.ANY, resolve=_nobody_asks)


@pytest.mark.parametrize("url", NOT_PUBLIC)
def test_under_public_an_address_that_is_not_public_is_refused(url: str) -> None:
    with pytest.raises(
        EndpointValidationError, match="only connects to model endpoints on the public"
    ):
        check_endpoint_allowed(url, PUBLIC)


@pytest.mark.parametrize("url", PUBLIC_ADDRESSES)
def test_under_public_a_public_address_is_allowed(url: str) -> None:
    check_endpoint_allowed(url, PUBLIC)


def test_under_public_a_name_is_judged_by_what_it_resolves_to() -> None:
    resolve = _names(
        {
            "models.example.com": ["93.184.216.34", "2606:4700:4700::1111"],
            "intranet.example.com": ["10.1.2.3"],
            "split.example.com": ["93.184.216.34", "10.1.2.3"],
            "v6.example.com": ["fd00::7"],
            "empty.example.com": [],
        }
    )

    check_endpoint_allowed("https://models.example.com/v1", PUBLIC, resolve=resolve)
    for refused in ("intranet", "split", "v6", "empty"):
        with pytest.raises(EndpointValidationError, match=f"{refused}.example.com is not one"):
            check_endpoint_allowed(f"https://{refused}.example.com/v1", PUBLIC, resolve=resolve)


def test_under_public_an_answer_that_is_not_an_address_is_not_trusted() -> None:
    resolve = _names({"odd.example.com": ["not-an-address"]})

    with pytest.raises(EndpointValidationError, match=r"odd\.example\.com is not one"):
        check_endpoint_allowed("https://odd.example.com/v1", PUBLIC, resolve=resolve)


def test_under_public_a_name_that_does_not_resolve_is_refused_in_words() -> None:
    with pytest.raises(
        EndpointValidationError, match="host name in the base URL could not be found"
    ):
        check_endpoint_allowed("https://typo.example.com/v1", PUBLIC, resolve=_names({}))


def test_the_port_the_name_is_resolved_for_is_the_one_in_the_address() -> None:
    asked: list[tuple[str, int]] = []

    def resolve(host: str, port: int) -> list[str]:
        asked.append((host, port))
        return ["93.184.216.34"]

    for url in ("https://a.example.com", "http://b.example.com", "http://c.example.com:11434/v1"):
        check_endpoint_allowed(url, PUBLIC, resolve=resolve)

    assert asked == [("a.example.com", 443), ("b.example.com", 80), ("c.example.com", 11434)]


# ---------------------------------------------------------------- what an endpoint says back

BODY = "x" * 400 + "SECRET-PAST-THE-LIMIT" + "y" * 5000


@pytest.mark.parametrize("api_type", ["openai_compatible", "anthropic", "ollama"])
@pytest.mark.parametrize("status", [200, 400, 401, 404, 429, 500, 502, 529])
async def test_a_body_that_is_not_json_is_not_read_back_beyond_the_error_limit(
    api_type: str, status: int
) -> None:
    client = build_client(
        api_type,
        base_url="http://models.example.com",
        model="example-model",
        api_key=KEY,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(status, text=f"<html>{BODY}</html>")
        ),
    )
    request = LLMRequest(call_key="call", prompt="hi")

    with pytest.raises(LLMError) as raised:
        await client.complete(request)
    with pytest.raises(LLMError) as streamed:
        _ = [chunk async for chunk in client.stream(request)]

    for failure in (raised.value, streamed.value):
        assert "SECRET-PAST-THE-LIMIT" not in str(failure)
        assert len(str(failure)) < MAX_ERROR_DETAIL + 200
