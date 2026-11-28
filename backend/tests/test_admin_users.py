"""Account management: what an administrator can do, and what stops them."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session

from account_helpers import WRITER_PASSWORD, WRITER_TWO_PASSWORD, Browser, add_user, enrol
from groundscribe.accounts.context import utc_now
from groundscribe.accounts.directory import UserDirectory
from groundscribe.accounts.enums import Role
from groundscribe.accounts.errors import AdministratorRequired, Conflict
from groundscribe.api.routes import admin as admin_routes
from groundscribe.api.schemas import AdminUserOut, IssuedSetupToken
from groundscribe.app.runtime import Runtime
from groundscribe.jobs.queue import JobQueue

ACCOUNT_FIELDS = {"id", "login", "display_name", "role", "status", "created_at"}


def _statuses(admin: Browser) -> dict[str, str]:
    return {user["login"]: user["status"] for user in admin.get("/admin/users").json()}


# ---------------------------------------------------------------- listing and creating


def test_the_list_shows_accounts_and_never_a_hash(
    admin: Browser, new_browser: Callable[..., Browser]
) -> None:
    enrol(admin, new_browser())
    admin.create_user("writer2", "Writer Two")

    users = admin.get("/admin/users").json()

    assert [(user["login"], user["role"], user["status"]) for user in users] == [
        ("admin", "administrator", "active"),
        ("writer", "user", "active"),
        ("writer2", "user", "pending"),
    ]
    assert all(set(user) == ACCOUNT_FIELDS for user in users)


def test_creating_an_account_returns_it_pending_with_a_one_time_token(admin: Browser) -> None:
    created = admin.create_user("Writer.Two", "  Writer Two ", "administrator")

    assert set(created) == {"user", "setup_token", "purpose", "expires_at"}
    assert created["user"] | {"id": "", "created_at": ""} == {
        "id": "",
        "created_at": "",
        "login": "writer.two",
        "display_name": "Writer Two",
        "role": "administrator",
        "status": "pending",
    }
    assert len(created["setup_token"]) >= 43


def test_a_sign_in_name_can_be_used_once_whatever_its_case(admin: Browser) -> None:
    admin.create_user("writer")

    again = admin.post(
        "/admin/users", json={"display_name": "Writer", "login": "WRITER", "role": "user"}
    )

    assert again.status_code == 409
    assert again.json() == {"detail": "That sign-in name is already in use.", "field": "login"}


@pytest.mark.parametrize(
    "body",
    [
        {"display_name": "Writer", "login": "ab", "role": "user"},
        {"display_name": "Writer", "login": "x" * 33, "role": "user"},
        {"display_name": "Writer", "login": "wri ter", "role": "user"},
        {"display_name": "   ", "login": "writer", "role": "user"},
        {"display_name": "x" * 81, "login": "writer", "role": "user"},
    ],
)
def test_an_account_with_a_malformed_name_is_refused_with_a_message(
    admin: Browser, body: dict[str, str]
) -> None:
    response = admin.post("/admin/users", json=body)

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
    assert _statuses(admin) == {"admin": "active"}


def test_an_unknown_role_is_refused_without_echoing_the_request(admin: Browser) -> None:
    response = admin.post(
        "/admin/users", json={"display_name": "Writer", "login": "writer", "role": "owner"}
    )

    assert response.status_code == 422
    (problem,) = response.json()["detail"]
    assert set(problem) == {"loc", "msg", "type"}
    assert problem["loc"] == ["body", "role"]


# ---------------------------------------------------------------- disabling and enabling


def test_disabling_ends_the_accounts_sessions_at_once_and_keeps_its_data(
    admin: Browser, new_browser: Callable[..., Browser], runtime: Runtime
) -> None:
    writer_browser = new_browser()
    writer = enrol(admin, writer_browser)
    with runtime.transaction() as session:
        job_id = JobQueue(session).enqueue(kind="check_claims", user_id=writer["id"]).id

    response = admin.post(f"/admin/users/{writer['id']}/disable")

    assert response.status_code == 200
    assert response.json()["status"] == "disabled"
    assert writer_browser.get("/auth/sessions").status_code == 401
    assert writer_browser.user() is None
    with runtime.read_transaction() as session:
        assert JobQueue(session).get(job_id) is not None
        assert UserDirectory(session, clock=utc_now).get(writer["id"]).password_hash is not None


def test_enabling_lets_the_account_sign_in_again_with_its_password(
    admin: Browser, new_browser: Callable[..., Browser]
) -> None:
    writer_browser = new_browser()
    writer = enrol(admin, writer_browser)
    admin.post(f"/admin/users/{writer['id']}/disable")

    response = admin.post(f"/admin/users/{writer['id']}/enable")

    assert response.json()["status"] == "active"
    assert writer_browser.user() is None
    assert writer_browser.sign_in("writer", WRITER_PASSWORD).status_code == 200


def test_disabling_twice_keeps_the_first_date(admin: Browser) -> None:
    created = admin.create_user()

    first = admin.post(f"/admin/users/{created['user']['id']}/disable")
    second = admin.post(f"/admin/users/{created['user']['id']}/disable")

    assert first.json() == second.json()
    assert _statuses(admin)["writer"] == "disabled"


def test_an_administrator_cannot_disable_themself(admin: Browser) -> None:
    me = admin.user()
    assert me is not None

    response = admin.post(f"/admin/users/{me['id']}/disable")

    assert response.status_code == 409
    assert response.json() == {"detail": "You cannot disable your own account."}
    assert _statuses(admin) == {"admin": "active"}


def test_the_last_active_administrator_cannot_be_disabled(db_session: Session) -> None:
    directory = UserDirectory(db_session, clock=utc_now)
    last = add_user(db_session, "admin", role=Role.ADMINISTRATOR)
    last.password_hash = "set"
    not_yet_set_up = add_user(db_session, "admin2", role=Role.ADMINISTRATOR)

    with pytest.raises(Conflict, match="last active administrator"):
        directory.disable(last, actor=not_yet_set_up)

    assert last.disabled_at is None


def test_an_administrator_can_disable_another_while_one_remains(
    admin: Browser, new_browser: Callable[..., Browser]
) -> None:
    second = enrol(admin, new_browser(), login="admin2", display_name="Admin", role="administrator")

    assert admin.post(f"/admin/users/{second['id']}/disable").status_code == 200


def test_an_unknown_account_is_404(admin: Browser) -> None:
    for action in ("disable", "enable", "reset"):
        response = admin.post(f"/admin/users/no-such-user/{action}")
        assert (response.status_code, response.json()) == (404, {"detail": "No such account."})


# ---------------------------------------------------------------- resetting


def test_a_reset_ends_sessions_but_the_password_works_until_the_link_is_used(
    admin: Browser, new_browser: Callable[..., Browser]
) -> None:
    writer_browser = new_browser()
    writer = enrol(admin, writer_browser)

    response = admin.post(f"/admin/users/{writer['id']}/reset")

    assert response.status_code == 200
    assert set(response.json()) == {"user", "setup_token", "purpose", "expires_at"}
    assert response.json()["user"]["status"] == "active"
    assert writer_browser.user() is None
    assert writer_browser.sign_in("writer", WRITER_PASSWORD).status_code == 200


def test_a_disabled_account_must_be_enabled_before_it_is_reset(admin: Browser) -> None:
    created = admin.create_user()
    admin.post(f"/admin/users/{created['user']['id']}/disable")

    response = admin.post(f"/admin/users/{created['user']['id']}/reset")

    assert response.status_code == 409
    assert "Enable it" in response.json()["detail"]


# ---------------------------------------------------------------- who may


def test_account_management_is_refused_to_anyone_but_an_administrator(
    admin: Browser, new_browser: Callable[..., Browser]
) -> None:
    writer_browser = new_browser()
    writer = enrol(admin, writer_browser)
    other = enrol(admin, new_browser(), login="writer2", password=WRITER_TWO_PASSWORD)
    body = {"display_name": "Writer", "login": "writer3", "role": "administrator"}

    answers = [
        writer_browser.get("/admin/users"),
        writer_browser.post("/admin/users", json=body),
        writer_browser.post(f"/admin/users/{other['id']}/disable"),
        writer_browser.post(f"/admin/users/{writer['id']}/enable"),
        writer_browser.post(f"/admin/users/{other['id']}/reset"),
        writer_browser.post("/admin/users/no-such-user/reset"),
    ]

    assert [answer.status_code for answer in answers] == [403] * 6
    assert answers[0].json() == {"detail": str(AdministratorRequired())}
    assert _statuses(admin) == {"admin": "active", "writer": "active", "writer2": "active"}


def test_no_admin_route_returns_anything_but_account_records() -> None:
    """The administrator role manages accounts; it opens no window onto content."""
    routes = [route for route in admin_routes.router.routes if isinstance(route, APIRoute)]

    assert len(routes) == 5
    for route in routes:
        assert route.response_model in (list[AdminUserOut], AdminUserOut, IssuedSetupToken), (
            f"{route.path} returns something other than an account record"
        )
    assert set(AdminUserOut.model_fields) == ACCOUNT_FIELDS


def test_an_administrator_cannot_reset_their_own_account(admin: Browser) -> None:
    me = admin.user()
    assert me is not None

    response = admin.post(f"/admin/users/{me['id']}/reset")

    assert response.status_code == 409
    assert "Settings" in response.json()["detail"]
    assert admin.user() is not None


def test_disabling_an_account_ends_its_outstanding_links_for_good(
    admin: Browser, browser: Browser
) -> None:
    created = admin.create_user()
    user_id = created["user"]["id"]

    admin.post(f"/admin/users/{user_id}/disable")
    admin.post(f"/admin/users/{user_id}/enable")

    assert browser.get(f"/setup/tokens/{created['setup_token']}").status_code == 404
    assert browser.use_setup_link(created["setup_token"], WRITER_PASSWORD).status_code == 404


def test_an_issued_link_says_whether_it_sets_or_resets_a_password(
    admin: Browser, browser: Browser
) -> None:
    created = admin.create_user()
    browser.use_setup_link(created["setup_token"], WRITER_PASSWORD)

    reset = admin.post(f"/admin/users/{created['user']['id']}/reset").json()

    assert (created["purpose"], reset["purpose"]) == ("setup", "reset")


def test_a_refusal_about_one_input_names_it(admin: Browser) -> None:
    admin.create_user()

    taken = admin.post(
        "/admin/users", json={"display_name": "Writer", "login": "writer", "role": "user"}
    )
    malformed = admin.post(
        "/admin/users", json={"display_name": "Writer", "login": "a b", "role": "user"}
    )
    nameless = admin.post(
        "/admin/users", json={"display_name": " ", "login": "writer-two", "role": "user"}
    )

    assert (taken.status_code, taken.json()["field"]) == (409, "login")
    assert (malformed.status_code, malformed.json()["field"]) == (422, "login")
    assert (nameless.status_code, nameless.json()["field"]) == (422, "display_name")
