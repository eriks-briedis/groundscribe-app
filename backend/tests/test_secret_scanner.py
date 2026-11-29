"""The scan has to fail when a secret is where it may not be, or the audits prove nothing.

Each test plants a secret in one place the audits read, and expects the scan to
name that place. A scan that could not fail would pass every audit.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

import pytest
from fastapi import FastAPI, Response

from account_helpers import Browser
from groundscribe.api.session_cookie import SESSION_COOKIE
from groundscribe.app.runtime import Runtime
from groundscribe.jobs.queue import JobQueue
from secret_scan import (
    FRAGMENT,
    MODEL_KEY,
    Evidence,
    Leak,
    Scene,
    Secret,
    assert_nothing_leaked,
    find_leaks,
)

KEY = Secret("model key", MODEL_KEY, fragments=True)


def _found(evidence: Evidence) -> list[Leak]:
    return find_leaks([KEY], evidence.sinks())


def _where(leaks: list[Leak]) -> set[str]:
    return {leak.sink for leak in leaks}


def _other_code_logs(level: int, message: str, **options: object) -> None:
    logging.getLogger("a.library").log(level, message, **options)  # type: ignore[arg-type]


def test_a_scan_of_a_clean_run_finds_nothing(evidence: Evidence) -> None:
    _other_code_logs(logging.INFO, "nothing to see")

    assert _found(evidence) == []


def test_a_scan_that_read_almost_nothing_fails_rather_than_passes(evidence: Evidence) -> None:
    with pytest.raises(AssertionError, match="places were read"):
        assert_nothing_leaked(evidence, minimum_sinks=10_000)


@pytest.mark.parametrize("level", [logging.DEBUG, logging.INFO, logging.WARNING, logging.ERROR])
def test_a_key_in_a_log_line_of_any_level_is_found(evidence: Evidence, level: int) -> None:
    _other_code_logs(level, f"connecting with {MODEL_KEY}")

    assert _where(_found(evidence)) == {"log"}


def test_a_key_in_the_traceback_of_a_logged_exception_is_found(evidence: Evidence) -> None:
    try:
        raise RuntimeError(f"failed with {MODEL_KEY}")
    except RuntimeError as error:
        _other_code_logs(logging.ERROR, "the call failed", exc_info=error)

    assert _where(_found(evidence)) == {"log"}


def test_a_key_in_a_field_of_a_log_record_is_found(evidence: Evidence) -> None:
    _other_code_logs(logging.INFO, "connected", extra={"detail": MODEL_KEY})

    assert _where(_found(evidence)) == {"log"}


def _serving(body: str, headers: dict[str, str]) -> Browser:
    application = FastAPI()

    @application.get("/leaky")
    def leaky() -> Response:
        return Response(body, headers=headers)

    return Browser(application)


def test_a_key_in_a_response_body_is_found(evidence: Evidence) -> None:
    evidence.browse(_serving(f"your key is {MODEL_KEY}", {})).get("/leaky")

    assert _where(_found(evidence)) == {"http body: GET /leaky #0"}


def test_a_key_in_a_response_header_is_found(evidence: Evidence) -> None:
    evidence.browse(_serving("", {"x-debug": f"Bearer {MODEL_KEY}"})).get("/leaky")

    assert _where(_found(evidence)) == {"http headers: GET /leaky #0"}


def test_a_token_in_the_cookie_made_for_it_is_not_found_but_in_any_other_header_is(
    evidence: Evidence,
) -> None:
    token = Secret("session token", "a-session-token-value")
    own = _serving("", {"set-cookie": f"{SESSION_COOKIE}={token.value}; HttpOnly; Path=/"})
    other = _serving("", {"set-cookie": f"elsewhere={token.value}; Path=/"})
    evidence.browse(own).get("/leaky")
    assert find_leaks([token], evidence.sinks()) == []

    evidence.browse(other).get("/leaky")

    assert _where(find_leaks([token], evidence.sinks())) == {"http headers: GET /leaky #0"}


def test_a_key_in_a_row_of_any_table_is_found(evidence: Evidence, runtime: Runtime) -> None:
    with runtime.transaction() as session:
        JobQueue(session).enqueue(kind="anything", payload={"note": MODEL_KEY})

    assert _where(_found(evidence)) == {"db:jobs"}


def test_a_key_in_a_stored_blob_is_found(evidence: Evidence, runtime: Runtime) -> None:
    runtime.blobs.put(f"a stored prompt quoting {MODEL_KEY}".encode())

    (place,) = _where(_found(evidence))
    assert place.startswith("blob: ")


def test_a_key_in_what_a_command_printed_is_found(evidence: Evidence) -> None:
    evidence.print_out("serve", f"listening, key {MODEL_KEY}")

    assert _where(_found(evidence)) == {"cli: serve"}


@pytest.mark.parametrize(
    ("form", "disguise"),
    [
        ("as written", lambda key: key),
        ("url-encoded", lambda key: __import__("urllib.parse").parse.quote(key, safe="")),
        ("json-escaped", lambda key: __import__("json").dumps(key)[1:-1]),
        ("base64", lambda key: __import__("base64").b64encode(key.encode()).decode()),
        (
            "url-safe base64",
            lambda key: __import__("base64").urlsafe_b64encode(key.encode()).decode(),
        ),
        ("hex", lambda key: key.encode().hex()),
        ("bearer", lambda key: f"Bearer {key}"),
        ("lower-cased", lambda key: key.lower()),
        ("first characters", lambda key: f"{key[:FRAGMENT]}…"),
        ("last characters", lambda key: f"…{key[-FRAGMENT:]}"),
    ],
)
def test_a_key_is_found_in_each_form_it_is_met_in(
    evidence: Evidence, form: str, disguise: Callable[[str], str]
) -> None:
    evidence.print_out("serve", f"saw {disguise(MODEL_KEY)} in the request")

    assert form in {leak.form for leak in _found(evidence)}


def test_a_secret_is_allowed_only_in_its_homes(evidence: Evidence, runtime: Runtime) -> None:
    hashed = Secret("stored hash", "a-stored-hash", homes=(r"db:users$",))
    evidence.print_out("serve", "a-stored-hash")

    assert _where(find_leaks([hashed], evidence.sinks())) == {"cli: serve"}


def test_the_session_and_link_tokens_of_a_run_are_harvested_and_hashes_are_at_home(
    scene: Scene,
) -> None:
    created = scene.admin.create_user("another")
    harvested = {secret.kind: secret for secret in scene.evidence.harvested()}

    assert harvested["link token"].value == created["setup_token"]
    assert {"session token", "CSRF token", "stored hash", "server key material"} <= set(harvested)
    assert find_leaks(scene.evidence.harvested(), scene.evidence.sinks()) == []
