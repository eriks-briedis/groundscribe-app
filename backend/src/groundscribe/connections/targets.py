"""A user's saved connection, ready to call.

Claim checking, drafting, requested edits and revising the article call this,
and it is the one place that turns the stored connection into a model target.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from sqlalchemy.orm import Session

from groundscribe.app.runtime import Runtime
from groundscribe.connections.store import ConnectionStore
from groundscribe.llm.endpoint import spellings
from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.llm.factory import ApiType, build_client
from groundscribe.llm.generation import StructuredGenerator
from groundscribe.llm.target import ModelTarget
from groundscribe.provenance.models import Operation
from groundscribe.provenance.redaction import Redactor


@dataclass(frozen=True)
class PreparedModel:
    """The target to call and a generator that keeps the connection's key out of what it records."""

    target: ModelTarget
    generator: StructuredGenerator

    async def stream_text(
        self,
        operation: Operation,
        *,
        template_id: str,
        variables: dict[str, Any],
        max_output_tokens: int,
        on_text: Callable[[str], None],
        cancelled: Callable[[], bool],
    ) -> str:
        """The text the model writes for a prompt, passed to ``on_text`` as it arrives.

        The output budget is ``max_output_tokens``, whatever the connection's own: what a
        job writes is long, and its length is the job's to bound. Raises
        :class:`~groundscribe.llm.generation.GenerationFailed`, and
        :class:`~groundscribe.llm.generation.GenerationCancelled` when ``cancelled`` says so.
        """
        result = await self.generator.generate_text(
            operation,
            replace(self.target, max_output_tokens=max_output_tokens),
            template_id=template_id,
            variables=variables,
            on_text=on_text,
            cancelled=cancelled,
        )
        return result.text


@dataclass(frozen=True)
class SavedConnection:
    """A user's connection as stored, with its key decrypted, and no client built from it yet.

    Reading it takes the database. Building the client can take the network: under
    the installation's public-only policy it resolves the endpoint's host name. So
    the two are separate steps, and a caller reads in a short transaction and
    builds once that has ended.
    """

    id: str
    name: str
    api_type: ApiType
    base_url: str
    model: str
    structured_output_mode: StructuredOutputMode
    #: Never shown: it stays out of ``repr`` and so out of logs and tracebacks.
    api_key: str = field(repr=False)

    def prepare(self, runtime: Runtime) -> PreparedModel:
        """The client, the target and the generator for this connection.

        Raises :class:`~groundscribe.llm.endpoint.EndpointValidationError` when
        the installation's endpoint policy does not allow the address. Blocks, as
        name resolution does, so a caller in an event loop runs it in a thread.
        """
        client = build_client(
            self.api_type,
            base_url=self.base_url,
            model=self.model,
            api_key=self.api_key or None,
        )
        target = ModelTarget(
            client=client,
            api_type=self.api_type.value,
            model=self.model,
            connection_id=self.id,
            structured_output_mode=self.structured_output_mode,
        )
        return PreparedModel(
            target=target,
            generator=runtime.generator(redactor=Redactor(secrets=spellings(self.api_key))),
        )


def read_connection(session: Session, runtime: Runtime, user_id: str) -> SavedConnection:
    """The user's saved connection.

    Raises :class:`~groundscribe.connections.errors.NoModelConnection` if they
    have none, and :class:`~groundscribe.connections.errors.KeyUnreadable` if its
    key cannot be decrypted.
    """
    store = ConnectionStore(session, secrets=runtime.secrets, clock=runtime.clock)
    connection = store.required(user_id)
    return SavedConnection(
        id=connection.id,
        name=connection.name,
        api_type=connection.api_type,
        base_url=connection.base_url,
        model=connection.model,
        # Prompted works on every endpoint, so it is what an untested connection uses.
        structured_output_mode=connection.structured_output_mode or StructuredOutputMode.PROMPTED,
        api_key=store.key_of(connection),
    )


def prepare_model(session: Session, runtime: Runtime, user_id: str) -> PreparedModel:
    """The user's connection as a target, with a generator that redacts its key.

    Reads and builds in one step, so the caller's transaction is open while the
    client is built; a caller that can avoid that uses :func:`read_connection` and
    :meth:`SavedConnection.prepare`.
    """
    return read_connection(session, runtime, user_id).prepare(runtime)


__all__ = ["PreparedModel", "SavedConnection", "prepare_model", "read_connection"]
