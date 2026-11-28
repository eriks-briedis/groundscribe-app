"""The small parts of the accounts package: passwords, tokens, labels and settings."""

from __future__ import annotations

from typing import Literal

import pytest
from argon2 import PasswordHasher

from account_helpers import CHROME_ON_MACOS, FIREFOX_ON_LINUX, cheap_passwords
from groundscribe.accounts.directory import clean_display_name, normalise_login
from groundscribe.accounts.errors import InvalidInput
from groundscribe.accounts.passwords import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    Passwords,
    check_password,
)
from groundscribe.accounts.settings import AccountSettings
from groundscribe.accounts.tokens import hash_token, new_token
from groundscribe.accounts.user_agent import UNKNOWN, session_label
from groundscribe.api.http import HttpSettings

# ---------------------------------------------------------------- passwords


def test_a_password_is_stored_as_an_argon2id_hash_and_verifies() -> None:
    passwords = cheap_passwords()

    stored = passwords.hash("correct horse battery")

    assert stored.startswith("$argon2id$")
    assert "correct horse battery" not in stored
    assert passwords.verify(stored, "correct horse battery")
    assert not passwords.verify(stored, "correct horse batterY")
    assert passwords.hash("correct horse battery") != stored


def test_the_default_parameters_are_the_librarys_recommended_ones() -> None:
    assert not Passwords().needs_rehash(PasswordHasher().hash("correct horse battery"))


def test_verifying_with_nothing_stored_is_a_no_that_still_does_the_work() -> None:
    worked: list[str] = []

    class Recording(PasswordHasher):
        def verify(self, hash: str | bytes, password: str | bytes) -> Literal[True]:
            worked.append(str(hash))
            return super().verify(hash, password)

    passwords = Passwords(Recording(time_cost=1, memory_cost=8, parallelism=1))

    assert passwords.verify(None, "anything at all") is False
    assert passwords.verify(None, "x" * (MAX_PASSWORD_LENGTH + 1)) is False
    assert len(worked) == 2
    assert worked[0].startswith("$argon2id$")


def test_something_that_is_not_a_hash_never_verifies() -> None:
    assert cheap_passwords().verify("not-a-hash", "anything at all") is False


def test_a_hash_made_with_other_parameters_needs_rehashing() -> None:
    old = cheap_passwords().hash("correct horse battery")
    current = Passwords(PasswordHasher(time_cost=2, memory_cost=16, parallelism=1))

    assert current.needs_rehash(old)
    assert not current.needs_rehash(current.hash("correct horse battery"))


def test_the_password_rules_are_length_and_not_the_sign_in_name() -> None:
    check_password("a" * MIN_PASSWORD_LENGTH, login="writer")
    check_password("a" * MAX_PASSWORD_LENGTH, login="writer")
    check_password("alllowercasenodigits", login="writer")

    for password, login in [
        ("a" * (MIN_PASSWORD_LENGTH - 1), "writer"),
        ("a" * (MAX_PASSWORD_LENGTH + 1), "writer"),
        ("Long.Sign-In_Name", "long.sign-in_name"),
    ]:
        with pytest.raises(InvalidInput):
            check_password(password, login=login)


# ---------------------------------------------------------------- names


@pytest.mark.parametrize(
    ("typed", "stored"),
    [("writer", "writer"), ("  Writer.Two ", "writer.two"), ("a_b-c.9", "a_b-c.9"), ("ABC", "abc")],
)
def test_a_sign_in_name_is_stored_lowercased(typed: str, stored: str) -> None:
    assert normalise_login(typed) == stored


@pytest.mark.parametrize("typed", ["", "ab", "a" * 33, "wri ter", "writer@example.com", "é" * 5])
def test_a_sign_in_name_outside_the_allowed_shape_is_refused(typed: str) -> None:
    with pytest.raises(InvalidInput):
        normalise_login(typed)


def test_a_display_name_is_trimmed_and_bounded() -> None:
    assert clean_display_name("  Writer Two ") == "Writer Two"
    for name in ("", "   ", "x" * 81):
        with pytest.raises(InvalidInput):
            clean_display_name(name)


# ---------------------------------------------------------------- tokens


def test_tokens_are_long_random_and_stored_as_sha256() -> None:
    first, second = new_token(), new_token()

    assert first != second
    assert len(first) >= 43
    assert len(hash_token(first)) == 64
    assert hash_token(first) == hash_token(first) != hash_token(second)
    assert first not in hash_token(first)


# ---------------------------------------------------------------- labels


@pytest.mark.parametrize(
    ("user_agent", "label"),
    [
        (CHROME_ON_MACOS, "Chrome on macOS"),
        (FIREFOX_ON_LINUX, "Firefox on Linux"),
        (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/126.0.0.0 Safari/537.36 Edg/126.0.0.0",
            "Edge on Windows",
        ),
        (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1",
            "Safari on iOS",
        ),
        (
            "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/126.0.0.0 Mobile Safari/537.36",
            "Chrome on Android",
        ),
        ("Mozilla/5.0 (Unknown) Firefox/127.0", "Firefox"),
        ("curl/8.5.0", UNKNOWN),
        ("", UNKNOWN),
    ],
)
def test_a_session_is_labelled_from_its_user_agent(user_agent: str, label: str) -> None:
    assert session_label(user_agent) == label


# ---------------------------------------------------------------- settings


def test_the_default_lifetimes() -> None:
    settings = AccountSettings.from_env({})

    assert settings == AccountSettings()
    assert (settings.session_idle.days, settings.session_max.days) == (14, 90)
    assert settings.setup_token_lifetime.total_seconds() == 72 * 3600


def test_the_lifetimes_are_read_from_the_environment() -> None:
    settings = AccountSettings.from_env(
        {
            "GROUNDSCRIBE_SESSION_IDLE_DAYS": "2",
            "GROUNDSCRIBE_SESSION_MAX_DAYS": " 30 ",
            "GROUNDSCRIBE_SETUP_TOKEN_HOURS": "1",
        }
    )

    assert (settings.session_idle.days, settings.session_max.days) == (2, 30)
    assert settings.setup_token_lifetime.total_seconds() == 3600


@pytest.mark.parametrize("value", ["0", "-1", "two", "1.5"])
def test_a_lifetime_that_is_not_a_positive_whole_number_stops_the_start(value: str) -> None:
    with pytest.raises(ValueError, match="GROUNDSCRIBE_SESSION_IDLE_DAYS"):
        AccountSettings.from_env({"GROUNDSCRIBE_SESSION_IDLE_DAYS": value})


def test_the_proxy_and_cookie_flags_are_off_unless_set() -> None:
    assert HttpSettings.from_env({}) == HttpSettings(trust_proxy=False, secure_cookies=False)
    assert HttpSettings.from_env({"GROUNDSCRIBE_TRUST_PROXY": " "}) == HttpSettings()
    assert HttpSettings.from_env(
        {"GROUNDSCRIBE_TRUST_PROXY": "1", "GROUNDSCRIBE_SECURE_COOKIES": "yes"}
    ) == HttpSettings(trust_proxy=True, secure_cookies=True)
