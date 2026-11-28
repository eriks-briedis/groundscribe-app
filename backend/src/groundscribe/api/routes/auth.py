"""Signing in and out, changing a password, and a user's own sessions."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from groundscribe.accounts.first_run import setup_required
from groundscribe.accounts.models import UserSession
from groundscribe.accounts.ownership import load_owned
from groundscribe.accounts.password_change import change_password
from groundscribe.accounts.sessions import SessionStore
from groundscribe.accounts.sign_in import sign_in
from groundscribe.api.access import identify
from groundscribe.api.deps import CurrentUser, IdentityDep, ReadSessionDep, RuntimeDep, SessionDep
from groundscribe.api.http import client_address
from groundscribe.api.schemas import (
    AuthStatus,
    ChangePasswordRequest,
    RevokedSessions,
    SessionOut,
    SignInRequest,
    UserOut,
)
from groundscribe.api.session_cookie import end_session, start_session

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/status", operation_id="get_auth_status")
def auth_status(request: Request, runtime: RuntimeDep) -> AuthStatus:
    """Who is signed in, and whether the installation still needs its administrator."""
    identity = identify(request)
    settings = runtime.account_settings
    return AuthStatus(
        setup_required=identity is None and setup_required(runtime),
        user=UserOut.model_validate(identity.user) if identity is not None else None,
        session_idle_days=settings.session_idle.days,
        setup_link_hours=int(settings.setup_token_lifetime.total_seconds() // 3600),
    )


@router.post("/sign-in", operation_id="sign_in")
def sign_in_route(
    body: SignInRequest, request: Request, response: Response, runtime: RuntimeDep
) -> UserOut:
    """Start a session. Every failure but a pause gives the same answer."""
    opened = sign_in(
        runtime,
        login=body.login,
        password=body.password,
        client_address=client_address(request),
        user_agent=request.headers.get("user-agent", ""),
    )
    start_session(request, response, opened, runtime.account_settings)
    return UserOut.model_validate(opened.user)


@router.post("/sign-out", operation_id="sign_out", status_code=204)
def sign_out(
    request: Request,
    response: Response,
    identity: IdentityDep,
    session: SessionDep,
    runtime: RuntimeDep,
) -> None:
    """End the current session on the server, not only in the browser."""
    sessions = SessionStore(session, settings=runtime.account_settings, clock=runtime.clock)
    sessions.revoke(session.get_one(UserSession, identity.session_id))
    end_session(request, response)


@router.post("/password", operation_id="change_password", status_code=204)
def change_password_route(
    body: ChangePasswordRequest, request: Request, identity: IdentityDep, runtime: RuntimeDep
) -> None:
    """Change the signed-in user's password and sign out their other browsers.

    Answers 429 with ``Retry-After`` after too many wrong current passwords.
    """
    change_password(
        runtime,
        identity,
        current_password=body.current_password,
        new_password=body.new_password,
        client_address=client_address(request),
    )


@router.get("/sessions", operation_id="list_sessions")
def list_sessions(
    identity: IdentityDep, session: ReadSessionDep, runtime: RuntimeDep
) -> list[SessionOut]:
    """The signed-in user's live sessions, newest first."""
    sessions = SessionStore(session, settings=runtime.account_settings, clock=runtime.clock)
    return [
        SessionOut(
            id=row.id,
            label=row.label,
            created_at=row.created_at,
            last_seen_at=row.last_seen_at,
            expires_at=row.expires_at,
            current=row.id == identity.session_id,
        )
        for row in sessions.live(identity.user.id)
    ]


@router.post("/sessions/revoke-others", operation_id="revoke_other_sessions")
def revoke_other_sessions(
    identity: IdentityDep, session: SessionDep, runtime: RuntimeDep
) -> RevokedSessions:
    """End every session of the signed-in user except the one making the request."""
    sessions = SessionStore(session, settings=runtime.account_settings, clock=runtime.clock)
    return RevokedSessions(revoked=sessions.revoke_all(identity.user.id, keep=identity.session_id))


@router.delete("/sessions/{session_id}", operation_id="revoke_session", status_code=204)
def revoke_session(
    session_id: str, user: CurrentUser, session: SessionDep, runtime: RuntimeDep
) -> None:
    """End one of the signed-in user's own sessions."""
    row = load_owned(session, UserSession, session_id, owner=user, what="session")
    SessionStore(session, settings=runtime.account_settings, clock=runtime.clock).revoke(row)


__all__ = ["router"]
