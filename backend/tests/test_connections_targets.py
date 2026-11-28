"""A saved connection as a model target, and a generator that keeps its key out of records."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from account_helpers import Browser
from connection_helpers import BASE_URL, KEY, MODEL, Clients, probed, saved
from groundscribe.app.runtime import Runtime
from groundscribe.connections.errors import NoModelConnection
from groundscribe.connections.targets import PreparedModel, prepare_model, target_for
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.llm.adapters.openai import OpenAIClient
from groundscribe.llm.endpoint import MODEL_ENDPOINTS_ENV, EndpointValidationError
from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.llm.fake import FakeLLMClient
from groundscribe.provenance.models import ModelInvocation
from llm_helpers import TEMPLATE, VALID, Assessment, write_templates

#: A passphrase no pattern would recognise as a credential: only the connection knows it is one.
PASSPHRASE = "correct horse battery staple"


def _user_id(browser: Browser) -> str:
    user = browser.user()
    assert user is not None
    return str(user["id"])


def _target(runtime: Runtime, user_id: str) -> Any:
    with runtime.read_transaction() as session:
        return target_for(session, runtime, user_id)


def _prepared(runtime: Runtime, user_id: str) -> PreparedModel:
    with runtime.read_transaction() as session:
        return prepare_model(session, runtime, user_id)


# ---------------------------------------------------------------- the target


def test_a_user_with_no_connection_has_no_target(writer: Browser, runtime: Runtime) -> None:
    with runtime.read_transaction() as session:
        with pytest.raises(NoModelConnection, match=r"Add a model connection in Settings first\."):
            target_for(session, runtime, _user_id(writer))
        with pytest.raises(NoModelConnection):
            prepare_model(session, runtime, _user_id(writer))


def test_another_users_connection_is_never_borrowed(
    writer: Browser, writer2: Browser, runtime: Runtime
) -> None:
    saved(writer)

    with runtime.read_transaction() as session, pytest.raises(NoModelConnection):
        target_for(session, runtime, _user_id(writer2))


def test_the_target_names_the_connection_and_calls_what_was_saved(
    writer: Browser, runtime: Runtime
) -> None:
    created = saved(writer, model="example-model-2")

    target = _target(runtime, _user_id(writer))

    assert isinstance(target.client, OpenAIClient)
    assert (target.api_type, target.model, target.connection_id) == (
        "openai_compatible",
        "example-model-2",
        created["id"],
    )


def test_the_target_calls_the_endpoint_with_the_key_that_was_saved(
    writer: Browser, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved(writer)
    built: list[dict[str, Any]] = []

    def build(api_type: str, **settings: Any) -> FakeLLMClient:
        built.append({"api_type": api_type, **settings})
        return FakeLLMClient()

    monkeypatch.setattr("groundscribe.connections.targets.build_client", build)

    _target(runtime, _user_id(writer))

    assert [
        (call["api_type"], call["base_url"], call["model"], call["api_key"]) for call in built
    ] == [("openai_compatible", BASE_URL, MODEL, KEY)]


def test_a_connection_without_a_key_is_called_without_one(
    writer: Browser, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved(writer, api_key=None)
    keys: list[Any] = []

    def build(api_type: str, **settings: Any) -> FakeLLMClient:
        keys.append(settings["api_key"])
        return FakeLLMClient()

    monkeypatch.setattr("groundscribe.connections.targets.build_client", build)

    _target(runtime, _user_id(writer))

    assert keys == [None]


def test_an_untested_connection_asks_for_prompted_structured_output(
    writer: Browser, runtime: Runtime
) -> None:
    saved(writer)

    target = _target(runtime, _user_id(writer))

    assert target.structured_output_mode is StructuredOutputMode.PROMPTED


def test_a_tested_connection_uses_the_mode_its_test_found(
    writer: Browser, runtime: Runtime, clients: Clients
) -> None:
    saved(writer, test_id=probed(writer)["test_id"])

    target = _target(runtime, _user_id(writer))

    assert target.structured_output_mode is StructuredOutputMode.NATIVE_SCHEMA


def test_settings_changed_after_a_test_fall_back_to_prompted(
    writer: Browser, runtime: Runtime, clients: Clients
) -> None:
    saved(writer, test_id=probed(writer)["test_id"])
    saved(writer, model="another-model")

    target = _target(runtime, _user_id(writer))

    assert target.structured_output_mode is StructuredOutputMode.PROMPTED


def test_the_installations_endpoint_policy_applies_each_time_a_target_is_built(
    writer: Browser, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved(writer, api_type="ollama", base_url="http://127.0.0.1:11434", api_key=None)
    monkeypatch.setenv(MODEL_ENDPOINTS_ENV, "public")

    with pytest.raises(EndpointValidationError, match="public internet"):
        _target(runtime, _user_id(writer))


# ---------------------------------------------------------------- the generator


def _stored_requests(runtime: Runtime) -> list[str]:
    with runtime.read_transaction() as session:
        snapshots = [
            session.get_one(ArtifactSnapshot, invocation.request_snapshot_id)
            for invocation in session.scalars(select(ModelInvocation))
        ]
        return [runtime.blobs.get(snapshot.content_hash).decode() for snapshot in snapshots]


async def _generate(
    runtime: Runtime, user_id: str, generator: Callable[..., Any], target: Any
) -> None:
    client = FakeLLMClient()
    client.script_response(TEMPLATE, VALID)
    operation = runtime.recorder().start_operation(kind="check_claims", user_id=user_id)
    await generator(
        operation,
        replace(target, client=client),
        template_id=TEMPLATE,
        variables={"claim": f"The key is {PASSPHRASE}."},
        schema=Assessment,
    )


async def test_the_prepared_generator_keeps_the_connections_key_out_of_what_it_records(
    writer: Browser, runtime: Runtime, tmp_path: Path
) -> None:
    write_templates(tmp_path / "prompts")
    saved(writer, api_key=PASSPHRASE)
    prepared = _prepared(runtime, _user_id(writer))

    await _generate(runtime, _user_id(writer), prepared.generator.generate, prepared.target)

    (stored,) = _stored_requests(runtime)
    assert PASSPHRASE not in stored
    assert "[REDACTED:secret]" in stored


async def test_without_the_connections_redactor_that_same_passphrase_would_be_stored(
    writer: Browser, runtime: Runtime, tmp_path: Path
) -> None:
    """The control for the test above: nothing but the registered key keeps it out."""
    write_templates(tmp_path / "prompts")
    saved(writer, api_key=PASSPHRASE)
    prepared = _prepared(runtime, _user_id(writer))

    await _generate(runtime, _user_id(writer), runtime.generator().generate, prepared.target)

    (stored,) = _stored_requests(runtime)
    assert PASSPHRASE in stored
