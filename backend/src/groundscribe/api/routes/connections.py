"""The signed-in user's model connection: save, read, test and remove.

There is no identifier in any path: the connection is the caller's, and nobody
else's can be addressed. Saving never contacts the endpoint; only the test does,
and it holds no database transaction while it runs.
"""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends

from groundscribe.api.connection_schemas import (
    ApiTypeOut,
    ConnectionReportOut,
    ConnectionTestOut,
    ConnectionTestRequest,
    CurrentConnection,
    ModelConnectionOut,
    SaveConnectionRequest,
)
from groundscribe.api.deps import (
    CurrentUser,
    ReadSessionDep,
    RuntimeDep,
    SessionDep,
    get_current_user,
)
from groundscribe.connections.models import ModelConnection
from groundscribe.connections.settings_form import check_endpoint, check_name
from groundscribe.connections.store import ConnectionStore
from groundscribe.connections.testing import ClientBuilder, run_connection_test
from groundscribe.llm.factory import ApiType, build_client

router = APIRouter(prefix="/settings", tags=["settings"], dependencies=[Depends(get_current_user)])


def get_client_builder() -> ClientBuilder:
    """How a test builds its client: the model layer's factory, unless a test says otherwise."""
    return build_client


ClientBuilderDep = Annotated[ClientBuilder, Depends(get_client_builder)]


def _connection_out(connection: ModelConnection) -> ModelConnectionOut:
    return ModelConnectionOut(
        id=connection.id,
        name=connection.name,
        api_type=connection.api_type,
        base_url=connection.base_url,
        model=connection.model,
        has_api_key=connection.api_key_encrypted is not None,
        structured_output_mode=connection.structured_output_mode,
        streaming=connection.streaming,
        tested_at=connection.tested_at,
        test_report=(
            None
            if connection.test_report is None
            else ConnectionReportOut.model_validate(connection.test_report)
        ),
        created_at=connection.created_at,
        updated_at=connection.updated_at,
    )


@router.get("/api-types", operation_id="list_api_types")
def list_api_types() -> list[ApiTypeOut]:
    """The API types a connection can speak, with an example base URL for each."""
    return [
        ApiTypeOut(id=member.value, label=member.label, base_url_hint=member.base_url_hint)
        for member in ApiType
    ]


@router.get("/model-connection", operation_id="get_model_connection")
def get_model_connection(
    user: CurrentUser, session: ReadSessionDep, runtime: RuntimeDep
) -> CurrentConnection:
    """The user's connection, or ``{"connection": null}`` before they save one."""
    connection = ConnectionStore(session, secrets=runtime.secrets, clock=runtime.clock).current(
        user.id
    )
    return CurrentConnection(connection=None if connection is None else _connection_out(connection))


@router.put("/model-connection", operation_id="save_model_connection")
def save_model_connection(
    body: SaveConnectionRequest, user: CurrentUser, session: SessionDep, runtime: RuntimeDep
) -> ModelConnectionOut:
    """Create or replace the user's connection. The endpoint is not contacted.

    ``api_key`` replaces the stored key; with ``keep_api_key`` and no key the
    stored one stays. Findings of a test are saved with the connection when
    ``test_id`` names one of exactly these settings from the last hour, and are
    otherwise dropped unless the settings are those already saved.
    """
    name = check_name(body.name)
    typed = check_endpoint(
        api_type=body.api_type, base_url=body.base_url, api_key=body.api_key, model=body.model
    )
    store = ConnectionStore(session, secrets=runtime.secrets, clock=runtime.clock)
    endpoint = store.with_key(user.id, typed, keep=body.keep_api_key)
    return _connection_out(store.save(user.id, name=name, endpoint=endpoint, test_id=body.test_id))


@router.delete("/model-connection", operation_id="delete_model_connection", status_code=204)
def delete_model_connection(user: CurrentUser, session: SessionDep, runtime: RuntimeDep) -> None:
    """Remove the connection and its test results. Answers 204 when there was none."""
    ConnectionStore(session, secrets=runtime.secrets, clock=runtime.clock).delete(user.id)


@router.post("/model-connection/test", operation_id="test_model_connection")
async def test_model_connection(
    body: ConnectionTestRequest,
    user: CurrentUser,
    runtime: RuntimeDep,
    build: ClientBuilderDep,
) -> ConnectionTestOut:
    """Test the settings in the form: a few small calls to the endpoint, at most six a minute.

    Nothing is saved. The answer's ``test_id`` is given to Save to attach the
    findings. With ``keep_api_key`` and no key, the stored key is used. Holds
    no database transaction while the endpoint is called.
    """
    if body.name is not None:
        check_name(body.name)
    # In a thread: under the public-only policy it resolves the host name.
    endpoint = await asyncio.to_thread(
        check_endpoint,
        api_type=body.api_type,
        base_url=body.base_url,
        api_key=body.api_key,
        model=body.model,
    )
    run = await run_connection_test(
        runtime, user.id, endpoint, keep_api_key=body.keep_api_key, build=build
    )
    report = run.report
    return ConnectionTestOut(
        test_id=run.test_id,
        report=ConnectionReportOut.model_validate(report.model_dump(mode="json")),
        model_ids=list(report.model_ids),
    )


__all__ = ["get_client_builder", "router"]
