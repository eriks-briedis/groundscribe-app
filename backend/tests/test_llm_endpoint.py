"""The precautions owed to an address somebody typed in."""

from __future__ import annotations

import socket
import ssl

import httpx
import pytest

from groundscribe.llm.endpoint import (
    CONNECT_TIMEOUT_SECONDS,
    MAX_ERROR_DETAIL,
    REDACTED_KEY,
    EndpointValidationError,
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
from groundscribe.llm.errors import LLMNetworkError, LLMTimeoutError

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
