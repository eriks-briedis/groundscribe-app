"""A whole account lifecycle, with a password typed where a name goes, searched everywhere.

The password is planted once and used for both accounts. The sweep covers every
response's body and headers, the log at every level, every row of every table
and every blob: a password or a token may be only where it belongs, which for a
hash is its own column, for a link token the one response that issues it, and
for a session or CSRF token the cookie that carries it.
"""

from __future__ import annotations

from collections.abc import Callable

from account_helpers import Browser
from groundscribe.accounts.throttle import LOGIN_FAILURE_LIMIT
from secret_scan import ACCOUNT_PASSWORD, CHANGED_PASSWORD, Scene, assert_nothing_leaked


def _lifecycle(scene: Scene, stranger: Browser, elsewhere: Browser, other: Browser) -> None:
    admin, writer = scene.admin, scene.writer
    # What people do: type the password as the name, then guess until paused.
    stranger.sign_in(ACCOUNT_PASSWORD, "some long password")
    for _ in range(LOGIN_FAILURE_LIMIT):
        stranger.sign_in("writer", "not the password")
    assert stranger.sign_in("writer", ACCOUNT_PASSWORD).status_code == 429

    elsewhere.sign_in("admin", ACCOUNT_PASSWORD)
    writer.post(
        "/auth/password", json={"current_password": "not the password", "new_password": "x" * 12}
    )
    writer.post(
        "/auth/password",
        json={"current_password": ACCOUNT_PASSWORD, "new_password": CHANGED_PASSWORD},
    )
    writer.get("/auth/sessions")
    writer.post("/auth/sessions/revoke-others")

    created = admin.create_user("writer2", "Writer Two")
    other.use_setup_link(created["setup_token"], ACCOUNT_PASSWORD)
    writer_id = created["user"]["id"]
    admin.post(f"/admin/users/{writer_id}/disable")
    other.sign_in("writer2", ACCOUNT_PASSWORD)
    admin.post(f"/admin/users/{writer_id}/enable")
    reset = admin.post(f"/admin/users/{writer_id}/reset")
    assert reset.status_code == 200
    other.use_setup_link(reset.json()["setup_token"], ACCOUNT_PASSWORD)
    admin.get("/admin/users")
    admin.post("/auth/sign-out")


def test_an_account_lifecycle_leaves_no_password_token_or_hash_where_it_does_not_belong(
    scene: Scene, new_browser: Callable[..., Browser]
) -> None:
    browsers = [scene.evidence.browse(new_browser()) for _ in range(3)]

    _lifecycle(scene, *browsers)

    assert_nothing_leaked(scene.evidence, minimum_sinks=50)
