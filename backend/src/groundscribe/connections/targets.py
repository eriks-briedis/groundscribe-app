"""A user's saved connection, ready to call.

Nothing calls this yet: drafting, edits and claim checking will, and this is
the one place that turns the stored connection into a model target.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from groundscribe.app.runtime import Runtime
from groundscribe.connections.store import ConnectionStore
from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.llm.factory import build_client
from groundscribe.llm.generation import StructuredGenerator
from groundscribe.llm.target import ModelTarget
from groundscribe.provenance.redaction import Redactor


@dataclass(frozen=True)
class PreparedModel:
    """The target to call and a generator that keeps the connection's key out of what it records."""

    target: ModelTarget
    generator: StructuredGenerator


def target_for(session: Session, runtime: Runtime, user_id: str) -> ModelTarget:
    """The user's connection as a target.

    Raises :class:`~groundscribe.connections.errors.NoModelConnection` if they
    have none. Builds the client with the key decrypted for the purpose, so
    the installation's endpoint policy applies again.
    """
    return _build(session, runtime, user_id)[0]


def prepare_model(session: Session, runtime: Runtime, user_id: str) -> PreparedModel:
    """:func:`target_for`, with a generator that redacts the connection's key."""
    target, key = _build(session, runtime, user_id)
    return PreparedModel(
        target=target, generator=runtime.generator(redactor=Redactor(secrets=[key]))
    )


def _build(session: Session, runtime: Runtime, user_id: str) -> tuple[ModelTarget, str]:
    store = ConnectionStore(session, secrets=runtime.secrets, clock=runtime.clock)
    connection = store.required(user_id)
    key = store.key_of(connection)
    client = build_client(
        connection.api_type,
        base_url=connection.base_url,
        model=connection.model,
        api_key=key or None,
    )
    target = ModelTarget(
        client=client,
        api_type=connection.api_type.value,
        model=connection.model,
        connection_id=connection.id,
        # Prompted works on every endpoint, so it is what an untested connection uses.
        structured_output_mode=connection.structured_output_mode or StructuredOutputMode.PROMPTED,
    )
    return target, key


__all__ = ["PreparedModel", "prepare_model", "target_for"]
