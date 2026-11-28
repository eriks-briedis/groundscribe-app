"""First-run setup and one-time password links.

Both are reachable without signing in, because both exist for someone who
cannot: the first administrator has no account yet, and the holder of a link
has no password yet. What stands in for a session is, respectively, an empty
users table and the token in the link.
"""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from groundscribe.accounts.first_run import create_first_administrator
from groundscribe.accounts.setup_links import describe_link, redeem_link
from groundscribe.api.deps import RuntimeDep
from groundscribe.api.schemas import SetPasswordRequest, SetupAdminRequest, SetupLinkOut, UserOut
from groundscribe.api.session_cookie import start_session

router = APIRouter(prefix="/setup", tags=["setup"])


@router.post("/admin", operation_id="setup_admin", status_code=201)
def setup_admin(
    body: SetupAdminRequest, request: Request, response: Response, runtime: RuntimeDep
) -> UserOut:
    """Create the administrator of a new installation and sign them in.

    Answers 409 once any user exists.
    """
    opened = create_first_administrator(
        runtime,
        display_name=body.display_name,
        login=body.login,
        password=body.password,
        user_agent=request.headers.get("user-agent", ""),
    )
    start_session(request, response, opened, runtime.account_settings)
    return UserOut.model_validate(opened.user)


@router.get("/tokens/{token}", operation_id="get_setup_link")
def get_setup_link(token: str, runtime: RuntimeDep) -> SetupLinkOut:
    """Whose password the link sets. 404 if it is unknown, used or expired."""
    user, purpose = describe_link(runtime, token)
    return SetupLinkOut(display_name=user.display_name, login=user.login, purpose=purpose)


@router.post("/tokens/{token}", operation_id="use_setup_link")
def use_setup_link(
    token: str,
    body: SetPasswordRequest,
    request: Request,
    response: Response,
    runtime: RuntimeDep,
) -> UserOut:
    """Set the password, sign out the account's other browsers, sign this one in."""
    opened = redeem_link(
        runtime,
        token,
        password=body.password,
        user_agent=request.headers.get("user-agent", ""),
    )
    start_session(request, response, opened, runtime.account_settings)
    return UserOut.model_validate(opened.user)


__all__ = ["router"]
