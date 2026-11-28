"""The cross-user check every route that names a row must pass.

A later phase that adds a table extends :data:`OWNED_ROUTES` (and
:data:`LISTING_ROUTES` for a route that lists rows), gives each route that
takes a body one in :data:`BODIES`, and passes the new identifiers to
:func:`assert_cannot_reach`. A completeness test fails when a route with a path
parameter is in neither table, so a route cannot be added without deciding
which it is.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from account_helpers import Browser

#: Routes that address one row by identifier. Asked for another user's row,
#: each must answer 404: the same answer as for a row that does not exist.
#:
#: In an order the owner can follow from top to bottom: a route that removes a
#: row comes after every route that needs it, and the one that ends the
#: session comes last.
OWNED_ROUTES: tuple[tuple[str, str], ...] = (
    ("GET", "/jobs/{job_id}"),
    ("GET", "/jobs/{job_id}/events"),
    ("GET", "/projects/{project_id}/document"),
    ("PUT", "/projects/{project_id}/document"),
    ("GET", "/projects/{project_id}/revisions"),
    ("GET", "/projects/{project_id}/revisions/{ordinal}"),
    ("PATCH", "/projects/{project_id}/revisions/{ordinal}"),
    ("GET", "/projects/{project_id}/revisions/{ordinal}/diff"),
    ("POST", "/projects/{project_id}/revisions/{ordinal}/restore"),
    ("PATCH", "/projects/{project_id}"),
    ("DELETE", "/projects/{project_id}"),
    ("DELETE", "/auth/sessions/{session_id}"),
)

#: What each route that takes a body is sent: a request its owner would have
#: accepted. A body that failed validation would be refused before the route
#: looked for the row, and the walk would prove nothing.
BODIES: dict[tuple[str, str], dict[str, Any]] = {
    ("PUT", "/projects/{project_id}/document"): {
        "document": {
            "type": "doc",
            "content": [
                {
                    "type": "paragraph",
                    "attrs": {"id": "intruder01"},
                    "content": [{"type": "text", "text": "Written by whoever asked."}],
                }
            ],
        },
        "base_etag": "",
        "force": True,
    },
    ("PATCH", "/projects/{project_id}/revisions/{ordinal}"): {"name": "Named by whoever asked"},
    ("POST", "/projects/{project_id}/revisions/{ordinal}/restore"): {
        "base_etag": "",
        "force": True,
    },
    ("PATCH", "/projects/{project_id}"): {"title": "Renamed by whoever asked"},
}

#: Path parameters that are a position, not an identifier. Every project has a
#: revision 1, so the number names nothing and cannot leak.
POSITIONS: dict[str, str] = {"ordinal": "1"}

#: Routes that list the signed-in user's rows. None may mention another user's.
LISTING_ROUTES: tuple[str, ...] = ("/auth/sessions", "/projects")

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
        path = template.format(**POSITIONS, **others)
        response = intruder.request(method, path, json=BODIES.get((method, template)))
        assert response.status_code == 404, f"{method} {path} answered {response.status_code}"
        _assert_silent(response.text, others, f"{method} {path}")
    for path in LISTING_ROUTES:
        response = intruder.get(path)
        assert response.status_code == 200, f"GET {path} answered {response.status_code}"
        _assert_silent(response.text, others, f"GET {path}")


def _assert_silent(body: str, others: Mapping[str, str], route: str) -> None:
    for name, identifier in others.items():
        assert identifier not in body, f"{route} revealed another user's {name}"


__all__ = [
    "BODIES",
    "EXEMPT_ROUTES",
    "LISTING_ROUTES",
    "OWNED_ROUTES",
    "POSITIONS",
    "assert_cannot_reach",
]
