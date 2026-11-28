"""Running a connection test on behalf of a user.

The test can take up to a minute of waiting on someone else's server, so no
database transaction is open while it runs: what it needs is read in one short
transaction and what it found is written in another.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Protocol

from groundscribe.app.runtime import Runtime
from groundscribe.connections.errors import AlreadyTesting
from groundscribe.connections.settings_form import Endpoint
from groundscribe.connections.store import ConnectionStore
from groundscribe.llm.connection_test import ConnectionReport, test_connection
from groundscribe.llm.factory import ApiType, build_client
from groundscribe.llm.protocol import LLMClient


class ClientBuilder(Protocol):
    """What :func:`~groundscribe.llm.factory.build_client` is to this module."""

    def __call__(
        self, api_type: ApiType, *, base_url: str, model: str, api_key: str | None
    ) -> LLMClient: ...


@dataclass(frozen=True)
class ConnectionTestRun:
    """What a test found, and the id Save is given to attach it."""

    test_id: str
    report: ConnectionReport


#: The users whose test is running in this process. A set is enough: it is read
#: and changed without awaiting, so one event loop cannot interleave two
#: requests there. Another process is held back by the rate limit alone.
_testing: set[str] = set()


async def run_connection_test(
    runtime: Runtime,
    user_id: str,
    endpoint: Endpoint,
    *,
    keep_api_key: bool,
    build: ClientBuilder = build_client,
) -> ConnectionTestRun:
    """Test ``endpoint`` for ``user_id``, and keep the result for an hour.

    With ``keep_api_key`` and no key in ``endpoint``, the user's stored key is
    the one used. Raises :class:`~groundscribe.connections.errors.AlreadyTesting`
    while another test of theirs runs, and
    :class:`~groundscribe.connections.errors.TooManyTests` over the rate limit.
    """
    if user_id in _testing:
        raise AlreadyTesting()
    _testing.add(user_id)
    try:
        tested = await asyncio.to_thread(_prepare, runtime, user_id, endpoint, keep_api_key)
        # In a thread because building the client may resolve a host name.
        client = await asyncio.to_thread(
            build,
            tested.api_type,
            base_url=tested.base_url,
            model=tested.model,
            api_key=tested.api_key or None,
        )
        report = await test_connection(client, model=tested.model)
        test_id = await asyncio.to_thread(_record, runtime, user_id, tested, report)
    finally:
        _testing.discard(user_id)
    return ConnectionTestRun(test_id=test_id, report=report)


def _prepare(runtime: Runtime, user_id: str, endpoint: Endpoint, keep_api_key: bool) -> Endpoint:
    with runtime.read_transaction() as session:
        store = ConnectionStore(session, secrets=runtime.secrets, clock=runtime.clock)
        store.refuse_if_testing_too_often(user_id)
        return store.with_key(user_id, endpoint, keep=keep_api_key)


def _record(runtime: Runtime, user_id: str, endpoint: Endpoint, report: ConnectionReport) -> str:
    with runtime.transaction() as session:
        store = ConnectionStore(session, secrets=runtime.secrets, clock=runtime.clock)
        return store.record_test(user_id, endpoint, report).id


__all__ = ["ClientBuilder", "ConnectionTestRun", "run_connection_test"]
