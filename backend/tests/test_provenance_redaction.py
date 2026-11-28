"""Redaction: the narrowest span is removed, and everything around it survives."""

from __future__ import annotations

import time
from typing import Any

import pytest

from groundscribe.provenance.redaction import Redactor


@pytest.fixture
def redactor() -> Redactor:
    return Redactor()


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ("call it with sk-live-0123456789abcdefghij please", "sk-live-0123456789abcdefghij"),
        ("Authorization: Bearer eyJhbGciOi.J9abc-def_123", "eyJhbGciOi.J9abc-def_123"),
        ("aws key AKIAIOSFODNN7EXAMPLE in the config", "AKIAIOSFODNN7EXAMPLE"),
        ("password=hunter2 was the whole problem", "hunter2"),
        ('config {"openai_api_key": "abc123xyz"}', "abc123xyz"),
    ],
)
def test_known_secret_shapes_are_removed_from_text(
    redactor: Redactor, text: str, secret: str
) -> None:
    """Recognisable credential shapes never survive into a persisted string."""
    redacted = redactor.redact_text(text)
    assert secret not in redacted
    assert "REDACTED" in redacted


def test_private_key_blocks_are_removed_entirely(redactor: Redactor) -> None:
    """A PEM block is redacted as a unit, not line by line."""
    text = (
        "here is the deploy key:\n"
        "-----BEGIN RSA PRIVATE KEY-----\n"
        "MIIEowIBAAKCAQEAsecretmaterialhere\n"
        "-----END RSA PRIVATE KEY-----\n"
        "use it wisely"
    )
    redacted = redactor.redact_text(text)
    assert "secretmaterialhere" not in redacted
    assert "BEGIN RSA PRIVATE KEY" not in redacted
    assert "here is the deploy key:" in redacted
    assert "use it wisely" in redacted


def test_confidential_markers_remove_the_marked_span_only(redactor: Redactor) -> None:
    """Authors can mark source material confidential; only the span is dropped."""
    text = "public intro [[CONFIDENTIAL]]unreleased revenue figures[[/CONFIDENTIAL]] public outro"
    redacted = redactor.redact_text(text)
    assert "unreleased revenue figures" not in redacted
    assert redacted == "public intro [REDACTED:confidential] public outro"


def test_registered_literal_secrets_are_removed_even_without_a_pattern() -> None:
    redactor = Redactor(secrets=["correct horse battery staple"])
    redacted = redactor.redact_text("the passphrase is correct horse battery staple, obviously")
    assert "correct horse battery staple" not in redacted
    assert redacted.startswith("the passphrase is ")


def test_ordinary_prose_is_left_byte_for_byte_intact(redactor: Redactor) -> None:
    """Redaction must not corrupt the payload it is protecting."""
    text = "The p99 latency dropped from 240ms to 90ms after the cache change."
    assert redactor.redact_text(text) == text


def test_sensitive_keys_are_redacted_by_name_whatever_the_value(redactor: Redactor) -> None:
    """A value under a sensitive key is redacted even if its shape is unremarkable."""
    payload = {"model": "gpt-x", "api_key": "plainlookingvalue", "authorization": 12345}
    redacted = redactor.redact_payload(payload)

    assert redacted["model"] == "gpt-x"
    assert "plainlookingvalue" not in str(redacted)
    # The keys survive: the record still shows that a key was supplied.
    assert set(redacted) == {"model", "api_key", "authorization"}
    assert redacted["api_key"] == "[REDACTED:api_key]"
    assert redacted["authorization"] == "[REDACTED:authorization]"


def test_payload_redaction_recurses_into_nested_structures(redactor: Redactor) -> None:
    """Secrets hide in nested message lists; redaction must reach them."""
    payload: dict[str, Any] = {
        "messages": [
            {"role": "system", "content": "be terse"},
            {"role": "user", "content": "my key is sk-live-0123456789abcdefghij"},
        ],
        "provider_config": {"headers": {"Authorization": "Bearer topsecrettoken123"}},
        "retries": 2,
    }

    redacted = redactor.redact_payload(payload)

    flattened = str(redacted)
    assert "sk-live-0123456789abcdefghij" not in flattened
    assert "topsecrettoken123" not in flattened
    # Structure and non-secret content are preserved.
    assert redacted["retries"] == 2
    assert redacted["messages"][0]["content"] == "be terse"
    assert redacted["messages"][1]["role"] == "user"


def test_redaction_does_not_mutate_the_caller_payload(redactor: Redactor) -> None:
    payload = {"api_key": "sk-live-0123456789abcdefghij"}
    redactor.redact_payload(payload)
    assert payload["api_key"] == "sk-live-0123456789abcdefghij"


def test_redaction_is_idempotent(redactor: Redactor) -> None:
    """Re-redacting stored content must not corrupt the placeholders."""
    once = redactor.redact_text("password=hunter2 and sk-live-0123456789abcdefghij")
    assert redactor.redact_text(once) == once


@pytest.mark.parametrize("key", ["max_tokens", "token_budget", "tokens_used", "key", "keyword"])
def test_provider_parameters_that_merely_mention_a_secret_word_survive(
    redactor: Redactor, key: str
) -> None:
    """Over-redaction is a failure too: these values are what a replay needs."""
    assert redactor.redact_payload({key: 2048}) == {key: 2048}
    assert redactor.redact_text(f"{key}=2048") == f"{key}=2048"


@pytest.mark.parametrize(
    "key", ["api_key", "access_token", "token", "client_secret", "private_key", "Authorization"]
)
def test_credential_keys_are_still_caught(redactor: Redactor, key: str) -> None:
    """The narrower rule must not have opened a hole on the way past."""
    assert redactor.redact_payload({key: "value"}) != {key: "value"}


def test_non_string_scalars_pass_through_unchanged(redactor: Redactor) -> None:
    """Numbers, booleans and nulls carry no secrets and must survive typed."""
    payload: dict[str, Any] = {"temperature": 0.2, "stream": False, "seed": None, "tags": ["a"]}
    assert redactor.redact_payload(payload) == payload


@pytest.mark.parametrize(
    "text",
    [
        "a" * 200_000,
        "word.word-" * 20_000,
        "k=" * 100_000,
        "password: " + "x" * 200_000,
        'token="' + "y" * 200_000,
        "https://" + "u:p/" * 50_000,
    ],
)
def test_a_long_unbroken_run_is_redacted_in_linear_time(redactor: Redactor, text: str) -> None:
    """The redactor runs on every stored payload and log line, whatever its shape."""
    started = time.perf_counter()

    redactor.redact_text(text)

    assert time.perf_counter() - started < 1.0


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ("Authorization: Basic d3JpdGVyOmh1bnRlcjI=", "d3JpdGVyOmh1bnRlcjI="),
        ("authorization: basic d3JpdGVyOmh1bnRlcjI=", "d3JpdGVyOmh1bnRlcjI="),
        ('{"Authorization": "Basic d3JpdGVyOmh1bnRlcjI="}', "d3JpdGVyOmh1bnRlcjI="),
        ("Authorization: Token abcdefghij", "abcdefghij"),
        ("authorization: bearer abcdefghijkl", "abcdefghijkl"),
        ("sent with bearer eyJhbGciOi.J9abc-def_123 today", "eyJhbGciOi.J9abc-def_123"),
        ("connect to postgresql://writer:hunter-two@db.example.com/app", "hunter-two"),
        ("proxy http://writer:p%40ss@localhost:3128 refused", "p%40ss"),
        ('password="correct horse battery staple"', "correct horse battery staple"),
        ("password: 'correct horse battery staple'", "correct horse"),
        ("password: correct horse battery staple\nuser: writer", "correct horse battery staple"),
        ("  api_key: abc def\n", "abc def"),
        ("the password: hunter2 was the whole problem", "hunter2"),
        ("user=writer password=hunter2", "hunter2"),
        ('note: "sent password=hunter2 again"', "hunter2"),
    ],
)
def test_credentials_in_common_shapes_are_removed(
    redactor: Redactor, text: str, secret: str
) -> None:
    redacted = redactor.redact_text(text)

    assert secret not in redacted
    assert "REDACTED" in redacted
    assert redactor.redact_text(redacted) == redacted


@pytest.mark.parametrize(
    "text",
    [
        "Her secret: she had left.",
        "The token: a unit of text a model reads.",
        "He kept one secret: Tuesday was the day.",
        "A bearer of bad news arrived, carrying certificates.",
        "See https://example.com/a:b for the basic understanding.",
        "It was 10:30 at example.com: nobody came.",
    ],
)
def test_prose_that_mentions_a_credential_word_survives(redactor: Redactor, text: str) -> None:
    """A stored model response is prose; a colon after "secret" is not an assignment."""
    assert redactor.redact_text(text) == text


def test_what_surrounds_a_removed_credential_survives(redactor: Redactor) -> None:
    redacted = redactor.redact_text("token=abc123 user=writer status=ok")

    assert redacted == "token=[REDACTED:credential] user=writer status=ok"
    assert (
        redactor.redact_text("postgresql://writer:hunter-two@db.example.com/app")
        == "postgresql://writer:[REDACTED:url_password]@db.example.com/app"
    )
    assert redactor.redact_text("password: one two\nuser: writer") == (
        "password: [REDACTED:credential]\nuser: writer"
    )
