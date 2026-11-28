"""The cross-user check every route that names a row must pass.

A later phase that adds a table extends :data:`OWNED_ROUTES` (and
:data:`LISTING_ROUTES` for a route that lists rows) and passes the new
identifiers to :func:`assert_cannot_reach`. A completeness test fails when a
route with a path parameter is in neither table, so a route cannot be added
without deciding which it is.
"""

from __future__ import annotations

from collections.abc import Mapping

from account_helpers import Browser

#: Routes that address one row by identifier. Asked for another user's row,
#: each must answer 404: the same answer as for a row that does not exist.
OWNED_ROUTES: tuple[tuple[str, str], ...] = (
    ("GET", "/jobs/{job_id}"),
    ("GET", "/jobs/{job_id}/events"),
    ("DELETE", "/auth/sessions/{session_id}"),
)

#: Routes that list the signed-in user's rows. None may mention another user's.
LISTING_ROUTES: tuple[str, ...] = ("/auth/sessions",)

#: Routes with a path parameter that are deliberately not owner-scoped, and why.
EXEMPT_ROUTES: dict[tuple[str, str], str] = {
    ("GET", "/setup/tokens/{token}"): "the token is the credential; it names its own account",
    ("POST", "/setup/tokens/{token}"): "the token is the credential; it names its own account",
    ("POST", "/admin/users/{user_id}/disable"): "account management: administrators only",
    ("POST", "/admin/users/{user_id}/enable"): "account management: administrators only",
    ("POST", "/admin/users/{user_id}/reset"): "account management: administrators only",
}


def assert_cannot_reach(intruder: Browser, others: Mapping[str, str]) -> None:
    """Assert that ``intruder`` gets nothing of the rows named in ``others``.

    ``others`` maps each path parameter used in :data:`OWNED_ROUTES` to the
    identifier of a row that belongs to somebody else.
    """
    for method, template in OWNED_ROUTES:
        path = template.format(**others)
        response = intruder.request(method, path)
        assert response.status_code == 404, f"{method} {path} answered {response.status_code}"
        _assert_silent(response.text, others, f"{method} {path}")
    for path in LISTING_ROUTES:
        response = intruder.get(path)
        assert response.status_code == 200, f"GET {path} answered {response.status_code}"
        _assert_silent(response.text, others, f"GET {path}")


def _assert_silent(body: str, others: Mapping[str, str], route: str) -> None:
    for name, identifier in others.items():
        assert identifier not in body, f"{route} revealed another user's {name}"


__all__ = ["EXEMPT_ROUTES", "LISTING_ROUTES", "OWNED_ROUTES", "assert_cannot_reach"]
