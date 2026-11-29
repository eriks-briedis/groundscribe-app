"""The signed-in user's access keys: list, make and revoke.

A key lets a program act for its owner on ``/mcp`` and nowhere else (see
:mod:`groundscribe.api.key_access`). The key is in the response to making it and
in no other: a list shows only the first characters.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from groundscribe.accounts.access_keys import AccessKeyStore
from groundscribe.accounts.models import AccessKey
from groundscribe.api.access_key_schemas import (
    AccessKeyList,
    AccessKeyOut,
    CreateAccessKeyRequest,
    CreatedAccessKey,
)
from groundscribe.api.deps import (
    CurrentUser,
    ReadSessionDep,
    RuntimeDep,
    SessionDep,
    get_current_user,
)

router = APIRouter(
    prefix="/settings/access-keys", tags=["settings"], dependencies=[Depends(get_current_user)]
)


def _key_out(row: AccessKey) -> AccessKeyOut:
    return AccessKeyOut(
        id=row.id,
        name=row.name,
        prefix=row.prefix,
        created_at=row.created_at,
        last_used_at=row.last_used_at,
    )


@router.get("", operation_id="list_access_keys")
def list_access_keys(
    user: CurrentUser, session: ReadSessionDep, runtime: RuntimeDep
) -> AccessKeyList:
    """The user's access keys, oldest first. None of them shows more than its first characters."""
    keys = AccessKeyStore(session, clock=runtime.clock).listing(user.id)
    return AccessKeyList(keys=[_key_out(row) for row in keys])


@router.post("", operation_id="create_access_key", status_code=201)
def create_access_key(
    body: CreateAccessKeyRequest, user: CurrentUser, session: SessionDep, runtime: RuntimeDep
) -> CreatedAccessKey:
    """Make a key for a program to use on ``/mcp``, at most ten a user.

    The answer holds the key. It is the only time it is shown: the server keeps
    a hash of it, so a key that is lost is revoked and made again.
    """
    made = AccessKeyStore(session, clock=runtime.clock).create(user, body.name)
    return CreatedAccessKey(**_key_out(made.row).model_dump(), key=made.token)


@router.delete("/{key_id}", operation_id="revoke_access_key", status_code=204)
def revoke_access_key(
    key_id: str, user: CurrentUser, session: SessionDep, runtime: RuntimeDep
) -> None:
    """Revoke the key: it stops working at once. Another user's key is not found."""
    AccessKeyStore(session, clock=runtime.clock).revoke(user, key_id)


__all__ = ["router"]
