"""What saving keeps of a test, and the database operations behind the connection."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select

from account_helpers import Browser, SteppedClock, add_user
from connection_helpers import BASE_URL, KEY, MODEL, Clients, connection, probed, saved
from groundscribe.app.runtime import Runtime
from groundscribe.connections.errors import KeyUnreadable, NothingToKeep, TooManyTests
from groundscribe.connections.fingerprint import fingerprint
from groundscribe.connections.models import ConnectionTest, ModelConnection
from groundscribe.connections.settings_form import Endpoint
from groundscribe.connections.store import TEST_LIFETIME, TESTS_PER_WINDOW, ConnectionStore
from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.llm.factory import ApiType
from groundscribe.privacy.encryption import KeyFileStore, SecretBox

ENDPOINT = Endpoint(ApiType.OPENAI_COMPATIBLE, BASE_URL, MODEL, KEY)

NATIVE = StructuredOutputMode.NATIVE_SCHEMA.value


def _store(runtime: Runtime, session: Any) -> ConnectionStore:
    return ConnectionStore(session, secrets=runtime.secrets, clock=runtime.clock)


def _tested_and_saved(writer: Browser, **overrides: Any) -> dict[str, Any]:
    result = probed(writer, **overrides)
    return saved(writer, test_id=result["test_id"], **overrides)


# ---------------------------------------------------------------- attaching a test


def test_the_findings_of_a_matching_test_are_saved_with_the_connection(
    writer: Browser, clients: Clients
) -> None:
    result = probed(writer)

    created = saved(writer, test_id=result["test_id"])

    assert created["structured_output_mode"] == NATIVE
    assert created["streaming"] is True
    assert created["tested_at"] == "2026-03-04T12:00:00Z"
    assert created["test_report"] == {
        key: value for key, value in result["report"].items() if key != "model_ids"
    }
    assert "model_ids" not in created["test_report"]
    assert connection(writer) == created


@pytest.mark.parametrize(
    "changed",
    [
        {"model": "other-model"},
        {"base_url": "https://api.example.com/v2"},
        {"api_type": "ollama"},
        {"api_key": "sk-test-another"},
        {"api_key": None},
    ],
    ids=["model", "base url", "api type", "key", "no key"],
)
def test_the_findings_of_a_test_of_other_settings_are_not_saved(
    writer: Browser, clients: Clients, changed: dict[str, Any]
) -> None:
    result = probed(writer)

    created = saved(writer, test_id=result["test_id"], **changed)

    assert [created[field] for field in ("structured_output_mode", "streaming", "tested_at")] == [
        None,
        None,
        None,
    ]
    assert created["test_report"] is None


def test_a_test_of_another_users_is_ignored_even_for_the_same_settings(
    writer: Browser, writer2: Browser, clients: Clients
) -> None:
    result = probed(writer2)

    created = saved(writer, test_id=result["test_id"])

    assert created["test_report"] is None
    assert created["tested_at"] is None


def test_a_test_id_that_names_nothing_is_ignored(writer: Browser) -> None:
    created = saved(writer, test_id="no-such-test")

    assert created["test_report"] is None


def test_a_test_is_attached_for_an_hour_and_not_a_moment_longer(
    writer: Browser, clients: Clients, clock: SteppedClock
) -> None:
    result = probed(writer)
    clock.advance(minutes=59, seconds=59)
    assert saved(writer, test_id=result["test_id"])["test_report"] is not None

    writer.delete("/settings/model-connection")
    result = probed(writer)
    clock.advance(hours=1)

    assert saved(writer, test_id=result["test_id"])["test_report"] is None


def test_a_test_can_be_attached_to_a_connection_that_already_exists(
    writer: Browser, clients: Clients
) -> None:
    saved(writer)
    result = probed(writer)

    created = saved(writer, test_id=result["test_id"])

    assert created["structured_output_mode"] == NATIVE


def test_a_saved_connection_is_tested_again_with_its_stored_key_and_saved_with_the_result(
    writer: Browser, clients: Clients, clock: SteppedClock
) -> None:
    saved(writer)
    clock.advance(minutes=5)
    again = probed(writer, api_key=None, keep_api_key=True)

    created = saved(writer, api_key=None, keep_api_key=True, test_id=again["test_id"])

    assert created["tested_at"] == "2026-03-04T12:05:00Z"
    assert created["has_api_key"] is True
    assert clients.built[-1].api_key == KEY


# ---------------------------------------------------------------- earlier findings


def test_findings_stay_when_the_settings_are_saved_unchanged(
    writer: Browser, clients: Clients
) -> None:
    first = _tested_and_saved(writer)

    renamed = saved(writer, name="Renamed", api_key=None, keep_api_key=True)

    assert renamed["test_report"] == first["test_report"]
    assert renamed["tested_at"] == first["tested_at"]
    assert renamed["structured_output_mode"] == NATIVE
    assert renamed["streaming"] is True


def test_findings_stay_when_the_same_key_is_typed_again(writer: Browser, clients: Clients) -> None:
    first = _tested_and_saved(writer)

    again = saved(writer)

    assert again["test_report"] == first["test_report"]


@pytest.mark.parametrize(
    "changed",
    [
        {"model": "other-model"},
        {"base_url": "https://api.example.com/v2"},
        {"api_type": "anthropic", "base_url": "https://api.example.com"},
        {"api_key": "sk-test-another"},
        {"api_key": None},
    ],
    ids=["model", "base url", "api type", "key", "key removed"],
)
def test_changed_settings_clear_what_an_earlier_test_found(
    writer: Browser, clients: Clients, changed: dict[str, Any]
) -> None:
    _tested_and_saved(writer)

    created = saved(writer, **changed)

    assert [
        created[field]
        for field in ("structured_output_mode", "streaming", "tested_at", "test_report")
    ] == [None, None, None, None]
    assert connection(writer) == created


def test_findings_that_a_newer_test_replaced_are_the_newer_ones(
    writer: Browser, clients: Clients, clock: SteppedClock
) -> None:
    _tested_and_saved(writer)
    clock.advance(minutes=3)

    newer = _tested_and_saved(writer)

    assert newer["tested_at"] == "2026-03-04T12:03:00Z"


def test_a_key_the_installation_can_no_longer_read_does_not_stop_it_being_replaced(
    writer: Browser, runtime: Runtime, tmp_path: Any
) -> None:
    saved(writer)
    other_keys = SecretBox(KeyFileStore(tmp_path / "other-keys", name="secrets"))
    with runtime.transaction() as session:
        row = session.scalars(select(ModelConnection)).one()
        row.api_key_encrypted = other_keys.encrypt(KEY)

    replaced = saved(writer, api_key="sk-test-replacement")

    assert replaced["test_report"] is None
    assert replaced["has_api_key"] is True


# ---------------------------------------------------------------- the key


def test_the_key_of_a_connection_the_installation_cannot_read_is_an_error_not_a_guess(
    writer: Browser, runtime: Runtime, tmp_path: Any
) -> None:
    saved(writer)
    other_keys = SecretBox(KeyFileStore(tmp_path / "other-keys", name="secrets"))
    with runtime.transaction() as session:
        row = session.scalars(select(ModelConnection)).one()
        row.api_key_encrypted = other_keys.encrypt(KEY)

    with runtime.read_transaction() as session, pytest.raises(KeyUnreadable):
        store = _store(runtime, session)
        store.key_of(store.required(row.user_id))


# ---------------------------------------------------------------- fingerprints


def test_a_fingerprint_changes_with_each_setting_and_never_holds_the_key() -> None:
    base = fingerprint(ENDPOINT)
    variants = [
        Endpoint(ApiType.ANTHROPIC, BASE_URL, MODEL, KEY),
        Endpoint(ApiType.OPENAI_COMPATIBLE, "https://api.example.com/v2", MODEL, KEY),
        Endpoint(ApiType.OPENAI_COMPATIBLE, BASE_URL, "other-model", KEY),
        Endpoint(ApiType.OPENAI_COMPATIBLE, BASE_URL, MODEL, "sk-test-another"),
        Endpoint(ApiType.OPENAI_COMPATIBLE, BASE_URL, MODEL, ""),
    ]

    assert len({base, *(fingerprint(variant) for variant in variants)}) == 6
    assert fingerprint(ENDPOINT) == base
    assert KEY not in base
    assert len(base) == 64


def test_neighbouring_settings_cannot_be_made_to_look_alike_by_moving_a_character() -> None:
    one = Endpoint(ApiType.OLLAMA, "http://localhost:11434", "a", "")
    other = Endpoint(ApiType.OLLAMA, "http://localhost:1143", "4a", "")

    assert fingerprint(one) != fingerprint(other)


# ---------------------------------------------------------------- test rows


def test_a_new_test_row_drops_the_users_rows_older_than_an_hour_and_nobody_elses(
    writer: Browser, writer2: Browser, runtime: Runtime, clients: Clients, clock: SteppedClock
) -> None:
    old = probed(writer)["test_id"]
    others = probed(writer2)["test_id"]
    clock.advance(minutes=59)
    recent = probed(writer)["test_id"]
    clock.advance(minutes=2)

    newest = probed(writer)["test_id"]

    with runtime.read_transaction() as session:
        kept = set(session.scalars(select(ConnectionTest.id)))
    assert old not in kept
    assert {others, recent, newest} <= kept


def test_a_row_is_dropped_when_it_turns_exactly_an_hour_old(
    writer: Browser, runtime: Runtime, clients: Clients, clock: SteppedClock
) -> None:
    old = probed(writer)["test_id"]
    clock.advance(seconds=TEST_LIFETIME.total_seconds())

    probed(writer)

    with runtime.read_transaction() as session:
        assert old not in set(session.scalars(select(ConnectionTest.id)))


def test_the_rows_hold_no_model_list(writer: Browser, runtime: Runtime, clients: Clients) -> None:
    result = probed(writer)

    with runtime.read_transaction() as session:
        row = session.get_one(ConnectionTest, result["test_id"])
    assert result["model_ids"] == [MODEL, "other-model"]
    assert "model_ids" not in row.report
    assert "other-model" not in str(row.report)
    assert row.fingerprint == fingerprint(ENDPOINT)
    assert (row.structured_output_mode, row.streaming) == (
        StructuredOutputMode.NATIVE_SCHEMA,
        True,
    )


# ---------------------------------------------------------------- the rate limit


def _record(runtime: Runtime, user_id: str, count: int) -> None:
    with runtime.transaction() as session:
        for _ in range(count):
            session.add(
                ConnectionTest(
                    id=uuid.uuid4().hex,
                    user_id=user_id,
                    fingerprint="f",
                    report={},
                    created_at=runtime.clock(),
                )
            )


def test_the_sixth_test_in_a_minute_is_allowed_and_the_seventh_is_not(
    runtime: Runtime, clock: SteppedClock
) -> None:
    with runtime.transaction() as session:
        add_user(session, "writer")
    _record(runtime, "writer", TESTS_PER_WINDOW - 1)
    with runtime.read_transaction() as session:
        _store(runtime, session).refuse_if_testing_too_often("writer")
    _record(runtime, "writer", 1)

    with runtime.read_transaction() as session, pytest.raises(TooManyTests) as refused:
        _store(runtime, session).refuse_if_testing_too_often("writer")

    assert refused.value.retry_after == timedelta(seconds=60)
    assert str(refused.value) == "Too many tests in a short time. Wait a moment and try again."


def test_the_wait_shrinks_as_the_oldest_test_leaves_the_minute(
    runtime: Runtime, clock: SteppedClock
) -> None:
    with runtime.transaction() as session:
        add_user(session, "writer")
    _record(runtime, "writer", TESTS_PER_WINDOW)
    clock.advance(seconds=45.5)

    with runtime.read_transaction() as session, pytest.raises(TooManyTests) as refused:
        _store(runtime, session).refuse_if_testing_too_often("writer")
    assert refused.value.retry_after == timedelta(seconds=15)

    clock.advance(seconds=14.5)
    with runtime.read_transaction() as session:
        _store(runtime, session).refuse_if_testing_too_often("writer")


def test_one_users_tests_do_not_count_against_another(runtime: Runtime) -> None:
    with runtime.transaction() as session:
        add_user(session, "writer")
        add_user(session, "writer2")
    _record(runtime, "writer", TESTS_PER_WINDOW)

    with runtime.read_transaction() as session:
        _store(runtime, session).refuse_if_testing_too_often("writer2")


# ---------------------------------------------------------------- keeping a key


def test_keeping_a_key_when_nothing_is_saved_says_what_to_do(runtime: Runtime) -> None:
    with runtime.transaction() as session:
        add_user(session, "writer")

    with runtime.read_transaction() as session:
        store = _store(runtime, session)
        with pytest.raises(NothingToKeep, match="Enter the key"):
            store.with_key(
                "writer", Endpoint(ApiType.OLLAMA, "http://localhost:11434", "m", ""), keep=True
            )
