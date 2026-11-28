"""Account management, for administrators only.

**The administrator role grants account management and nothing else.** Every
route here answers with account records: a name, a sign-in name, a role, a
status. None returns, lists, searches or exports anything a user has written,
uploaded or configured, and none must ever be added: an administrator who needs
to read a user's work has no route to do it through. A test walks this router
and fails if a response model other than the account ones appears.

Password hashes and session tokens are never returned. The one secret that
leaves the server is a one-time link token, shown once to the administrator
who asked for it.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from groundscribe.accounts.directory import UserDirectory
from groundscribe.accounts.management import AccountManager
from groundscribe.accounts.models import User
from groundscribe.accounts.setup_tokens import IssuedToken
from groundscribe.api.deps import AdminUser, ReadSessionDep, RuntimeDep, SessionDep, get_admin_user
from groundscribe.api.schemas import AdminUserOut, CreateUserRequest, IssuedSetupToken
from groundscribe.app.runtime import Runtime

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(get_admin_user)])


def _manager(session: Session, runtime: Runtime) -> AccountManager:
    return AccountManager(session, settings=runtime.account_settings, clock=runtime.clock)


def _target(user_id: str, session: Session, runtime: Runtime) -> User:
    return UserDirectory(session, clock=runtime.clock).get(user_id)


def _issued(user: User, issued: IssuedToken) -> IssuedSetupToken:
    return IssuedSetupToken(
        user=AdminUserOut.model_validate(user),
        setup_token=issued.token,
        purpose=issued.purpose,
        expires_at=issued.expires_at,
    )


@router.get("/users", operation_id="list_users")
def list_users(session: ReadSessionDep, runtime: RuntimeDep) -> list[AdminUserOut]:
    """Every account, oldest first."""
    return [
        AdminUserOut.model_validate(user)
        for user in UserDirectory(session, clock=runtime.clock).all()
    ]


@router.post("/users", operation_id="create_user", status_code=201)
def create_user(
    body: CreateUserRequest, admin: AdminUser, session: SessionDep, runtime: RuntimeDep
) -> IssuedSetupToken:
    """Create an account with no password, and the link that lets its owner set one."""
    user, issued = _manager(session, runtime).create(
        display_name=body.display_name, login=body.login, role=body.role, actor=admin
    )
    return _issued(user, issued)


@router.post("/users/{user_id}/disable", operation_id="disable_user")
def disable_user(
    user_id: str, admin: AdminUser, session: SessionDep, runtime: RuntimeDep
) -> AdminUserOut:
    """Stop an account signing in and end its sessions. Its work is kept."""
    user = _target(user_id, session, runtime)
    _manager(session, runtime).disable(user, actor=admin)
    return AdminUserOut.model_validate(user)


@router.post("/users/{user_id}/enable", operation_id="enable_user")
def enable_user(
    user_id: str, admin: AdminUser, session: SessionDep, runtime: RuntimeDep
) -> AdminUserOut:
    """Let a disabled account sign in again."""
    user = _target(user_id, session, runtime)
    _manager(session, runtime).enable(user, actor=admin)
    return AdminUserOut.model_validate(user)


@router.post("/users/{user_id}/reset", operation_id="reset_user")
def reset_user(
    user_id: str, admin: AdminUser, session: SessionDep, runtime: RuntimeDep
) -> IssuedSetupToken:
    """Issue a link for setting a new password, and end the account's sessions.

    Answers 409 for the administrator's own account, which is changed in Settings.
    """
    user = _target(user_id, session, runtime)
    return _issued(user, _manager(session, runtime).reset(user, actor_id=admin.id))


__all__ = ["router"]
