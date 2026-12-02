"""The cross-user check every route that names a row must pass.

Whoever adds a table extends :data:`OWNED_ROUTES` (and
:data:`LISTING_ROUTES` for a route that lists rows), gives each route that
takes a body one in :data:`BODIES`, and passes the new identifiers to
:func:`assert_cannot_reach`. A completeness test fails when a route with a path
parameter is in neither table, so a route cannot be added without deciding
which it is.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from account_helpers import Browser, ClientResponse

#: Routes that address one row by identifier. Asked for another user's row,
#: each must answer 404: the same answer as for a row that does not exist.
#:
#: In an order the owner can follow from top to bottom: a route that removes a
#: row comes after every route that needs it, and the one that ends the
#: session comes last. The comment routes come before the save, which would take
#: the comment's mark out of the article and so out of reach of a request for edits.
OWNED_ROUTES: tuple[tuple[str, str], ...] = (
    ("GET", "/jobs/{job_id}"),
    ("GET", "/jobs/{job_id}/events"),
    ("GET", "/projects/{project_id}"),
    ("GET", "/projects/{project_id}/articles"),
    ("POST", "/projects/{project_id}/articles"),
    ("GET", "/projects/{project_id}/articles/{article_id}/document"),
    ("GET", "/projects/{project_id}/articles/{article_id}/tables"),
    ("GET", "/projects/{project_id}/articles/{article_id}/tables/{table_id}/fresh"),
    ("GET", "/projects/{project_id}/articles/{article_id}/comments"),
    ("PUT", "/projects/{project_id}/articles/{article_id}/comments/{comment_id}"),
    ("POST", "/projects/{project_id}/articles/{article_id}/comments/fix"),
    ("DELETE", "/projects/{project_id}/articles/{article_id}/comments/fix"),
    ("POST", "/projects/{project_id}/articles/{article_id}/proposals/decisions"),
    ("DELETE", "/projects/{project_id}/articles/{article_id}/comments/{comment_id}"),
    ("PUT", "/projects/{project_id}/articles/{article_id}/document"),
    ("GET", "/projects/{project_id}/articles/{article_id}/revisions"),
    ("GET", "/projects/{project_id}/articles/{article_id}/revisions/{ordinal}"),
    ("PATCH", "/projects/{project_id}/articles/{article_id}/revisions/{ordinal}"),
    ("GET", "/projects/{project_id}/articles/{article_id}/revisions/{ordinal}/diff"),
    ("POST", "/projects/{project_id}/articles/{article_id}/revisions/{ordinal}/restore"),
    ("GET", "/projects/{project_id}/sources"),
    ("POST", "/projects/{project_id}/sources"),
    ("POST", "/projects/{project_id}/sources/text"),
    ("GET", "/projects/{project_id}/sources/search"),
    ("GET", "/projects/{project_id}/sources/{source_id}"),
    ("GET", "/projects/{project_id}/sources/{source_id}/tables"),
    ("GET", "/projects/{project_id}/sources/{source_id}/tables/{index}"),
    ("GET", "/projects/{project_id}/articles/{article_id}/claims"),
    ("POST", "/projects/{project_id}/articles/{article_id}/claims/check"),
    ("GET", "/projects/{project_id}/articles/{article_id}/claims/{claim_id}"),
    ("GET", "/projects/{project_id}/articles/{article_id}/claims/{claim_id}/candidates"),
    ("POST", "/projects/{project_id}/articles/{article_id}/claims/{claim_id}/evidence"),
    ("POST", "/projects/{project_id}/articles/{article_id}/claims/{claim_id}/resolve"),
    ("POST", "/projects/{project_id}/articles/{article_id}/claims/{claim_id}/reopen"),
    (
        "DELETE",
        "/projects/{project_id}/articles/{article_id}/claims/{claim_id}/evidence/{evidence_id}",
    ),
    ("DELETE", "/projects/{project_id}/articles/{article_id}/claims/{claim_id}"),
    ("POST", "/projects/{project_id}/articles/{article_id}/draft"),
    ("GET", "/projects/{project_id}/articles/{article_id}/draft"),
    ("DELETE", "/projects/{project_id}/articles/{article_id}/draft"),
    ("POST", "/projects/{project_id}/articles/{article_id}/revision"),
    ("GET", "/projects/{project_id}/articles/{article_id}/revision"),
    ("DELETE", "/projects/{project_id}/articles/{article_id}/revision"),
    ("POST", "/projects/{project_id}/articles/{article_id}/revision/decision"),
    ("POST", "/projects/{project_id}/articles/{article_id}/review"),
    ("GET", "/projects/{project_id}/articles/{article_id}/review"),
    ("DELETE", "/projects/{project_id}/articles/{article_id}/review"),
    ("POST", "/projects/{project_id}/articles/{article_id}/review/notes/{note_id}/decision"),
    ("GET", "/projects/{project_id}/traces"),
    ("GET", "/projects/{project_id}/traces/{operation_id}"),
    ("GET", "/projects/{project_id}/traces/{operation_id}/calls/{call_id}"),
    ("GET", "/settings/traces/{operation_id}"),
    ("GET", "/settings/traces/{operation_id}/calls/{call_id}"),
    ("PATCH", "/projects/{project_id}/sources/{source_id}"),
    ("POST", "/projects/{project_id}/sources/{source_id}/revisions"),
    ("POST", "/projects/{project_id}/sources/{source_id}/retry"),
    ("GET", "/projects/{project_id}/sources/{source_id}/revisions/{ordinal}/segments"),
    ("GET", "/projects/{project_id}/sources/{source_id}/revisions/{ordinal}/changes"),
    ("GET", "/projects/{project_id}/sources/{source_id}/revisions/{ordinal}/text"),
    ("GET", "/projects/{project_id}/sources/{source_id}/revisions/{ordinal}/original"),
    ("DELETE", "/projects/{project_id}/sources/{source_id}"),
    ("DELETE", "/projects/{project_id}/traces"),
    ("PATCH", "/projects/{project_id}/articles/{article_id}"),
    ("POST", "/projects/{project_id}/articles/{article_id}/duplicate"),
    ("DELETE", "/projects/{project_id}/articles/{article_id}"),
    ("PATCH", "/projects/{project_id}"),
    ("DELETE", "/projects/{project_id}"),
    ("DELETE", "/settings/access-keys/{key_id}"),
    ("DELETE", "/auth/sessions/{session_id}"),
)

#: The words of the writer's comment in the walk, and the id of the edit suggested for it.
COMMENT_BODY = "Shorten this."
PROPOSAL = "proposal0001"

#: The writer's line for the editor that the walk offers, which only its owner may set.
REVIEW_BRIEF = "Set by whoever asked."

#: What each route that takes a body is sent: a request its owner would have
#: accepted. A body that failed validation would be refused before the route
#: looked for the row, and the walk would prove nothing.
BODIES: dict[tuple[str, str], dict[str, Any]] = {
    ("PUT", "/projects/{project_id}/articles/{article_id}/document"): {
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
    ("PATCH", "/projects/{project_id}/articles/{article_id}/revisions/{ordinal}"): {
        "name": "Named by whoever asked"
    },
    ("POST", "/projects/{project_id}/articles/{article_id}/revisions/{ordinal}/restore"): {
        "base_etag": "",
        "force": True,
    },
    ("PATCH", "/projects/{project_id}"): {"title": "Renamed by whoever asked"},
    ("PATCH", "/projects/{project_id}/articles/{article_id}"): {
        "title": "Renamed by whoever asked"
    },
    ("POST", "/projects/{project_id}/articles"): {"title": "Added by whoever asked"},
    ("POST", "/projects/{project_id}/sources/text"): {
        "name": "eval-run-notes",
        "text": "Added by whoever asked.",
    },
    ("PATCH", "/projects/{project_id}/sources/{source_id}"): {"name": "Renamed by whoever asked"},
    # The passage the owner already linked, in the source named by BODY_IDS.
    ("POST", "/projects/{project_id}/articles/{article_id}/claims/{claim_id}/evidence"): {
        "revision_ordinal": 1,
        "segment_ordinal": 0,
    },
    ("POST", "/projects/{project_id}/articles/{article_id}/claims/{claim_id}/resolve"): {
        "reason": "source_wrong"
    },
    ("POST", "/projects/{project_id}/articles/{article_id}/claims/check"): {"scope": "all"},
    ("POST", "/projects/{project_id}/articles/{article_id}/draft"): {
        "pointers": "Drafted by whoever asked."
    },
    # What the owner's comment already says, so the owner's request changes nothing.
    ("PUT", "/projects/{project_id}/articles/{article_id}/comments/{comment_id}"): {
        "body": COMMENT_BODY,
        "quote": "A sentence.",
    },
    ("POST", "/projects/{project_id}/articles/{article_id}/comments/fix"): {"comment_ids": None},
    ("POST", "/projects/{project_id}/articles/{article_id}/revision"): {"comment_ids": None},
    ("POST", "/projects/{project_id}/articles/{article_id}/revision/decision"): {
        "job_id": "no-such-job",
        "decision": "accepted",
    },
    ("POST", "/projects/{project_id}/articles/{article_id}/proposals/decisions"): {
        "decisions": [{"proposal_id": PROPOSAL, "decision": "accepted"}]
    },
    ("POST", "/projects/{project_id}/articles/{article_id}/review"): {"brief": REVIEW_BRIEF},
    ("POST", "/projects/{project_id}/articles/{article_id}/review/notes/{note_id}/decision"): {
        "decision": "discarded"
    },
}

#: Fields of a body that name a row, and which identifier fills them in.
BODY_IDS: dict[tuple[str, str], dict[str, str]] = {
    ("POST", "/projects/{project_id}/articles/{article_id}/claims/{claim_id}/evidence"): {
        "source_id": "source_id"
    },
}

#: What each route that takes a query string is sent.
QUERIES: dict[tuple[str, str], dict[str, str]] = {
    ("GET", "/projects/{project_id}/sources/search"): {"q": "tests passed"},
}

#: The file each route that takes one is sent, as the browser's form would.
UPLOAD = ("eval-run-notes.md", b"Added by whoever asked.", "text/markdown")
FILES: dict[tuple[str, str], tuple[str, bytes, str]] = {
    ("POST", "/projects/{project_id}/sources"): UPLOAD,
    ("POST", "/projects/{project_id}/sources/{source_id}/revisions"): UPLOAD,
}

#: What its owner is answered where it is not 200 or 204.
OWNER_STATUS: dict[tuple[str, str], int] = {
    ("POST", "/projects/{project_id}/articles"): 201,
    ("POST", "/projects/{project_id}/articles/{article_id}/duplicate"): 201,
    ("POST", "/projects/{project_id}/sources"): 201,
    ("POST", "/projects/{project_id}/sources/text"): 201,
    ("POST", "/projects/{project_id}/sources/{source_id}/revisions"): 201,
    # The source is read, so there is nothing to retry: refused, but found.
    ("POST", "/projects/{project_id}/sources/{source_id}/retry"): 409,
    ("POST", "/projects/{project_id}/articles/{article_id}/claims/check"): 202,
    ("POST", "/projects/{project_id}/articles/{article_id}/draft"): 202,
    ("POST", "/projects/{project_id}/articles/{article_id}/comments/fix"): 202,
    ("POST", "/projects/{project_id}/articles/{article_id}/review"): 202,
    # The owner's article has no note on the whole of it, and no revision waits: refused, but found.
    ("POST", "/projects/{project_id}/articles/{article_id}/revision"): 422,
    ("POST", "/projects/{project_id}/articles/{article_id}/revision/decision"): 409,
    # Its claim is in the article, so it is not a proposal to discard: refused, but found.
    ("DELETE", "/projects/{project_id}/articles/{article_id}/claims/{claim_id}"): 409,
}

#: Path parameters that are a position, not an identifier. Every article has a
#: revision 1, and every table is counted from 0, so the number names nothing and cannot leak.
POSITIONS: dict[str, str] = {"ordinal": "1", "index": "0"}

#: Routes that list the signed-in user's rows. None may mention another user's.
LISTING_ROUTES: tuple[str, ...] = (
    "/auth/sessions",
    "/projects",
    "/settings/access-keys",
    "/settings/traces",
)

#: Routes with a path parameter that are deliberately not owner-scoped, and why.
EXEMPT_ROUTES: dict[tuple[str, str], str] = {
    ("GET", "/setup/tokens/{token}"): "the token is the credential; it names its own account",
    ("POST", "/setup/tokens/{token}"): "the token is the credential; it names its own account",
    ("POST", "/admin/users/{user_id}/disable"): "account management: administrators only",
    ("POST", "/admin/users/{user_id}/enable"): "account management: administrators only",
    ("POST", "/admin/users/{user_id}/reset"): "account management: administrators only",
}


def send(browser: Browser, method: str, template: str, ids: Mapping[str, str]) -> ClientResponse:
    """The request the harness makes to one route, with ``ids`` in its path."""
    route = (method, template)
    file = FILES.get(route)
    body = BODIES.get(route)
    if body is not None:
        body = {**body, **{field: ids[name] for field, name in BODY_IDS.get(route, {}).items()}}
    return browser.request(
        method,
        template.format(**POSITIONS, **ids),
        json=body,
        params=QUERIES.get(route),
        files={"file": file} if file else None,
    )


def assert_cannot_reach(intruder: Browser, others: Mapping[str, str]) -> None:
    """Assert that ``intruder`` gets nothing of the rows named in ``others``.

    ``others`` maps each path parameter used in :data:`OWNED_ROUTES` to the
    identifier of a row that belongs to somebody else.
    """
    for method, template in OWNED_ROUTES:
        response = send(intruder, method, template, others)
        assert response.status_code == 404, f"{method} {template} answered {response.status_code}"
        _assert_silent(response.text, others, f"{method} {template}")
    for path in LISTING_ROUTES:
        response = intruder.get(path)
        assert response.status_code == 200, f"GET {path} answered {response.status_code}"
        _assert_silent(response.text, others, f"GET {path}")


def _assert_silent(body: str, others: Mapping[str, str], route: str) -> None:
    for name, identifier in others.items():
        assert identifier not in body, f"{route} revealed another user's {name}"


__all__ = [
    "BODIES",
    "BODY_IDS",
    "COMMENT_BODY",
    "EXEMPT_ROUTES",
    "FILES",
    "LISTING_ROUTES",
    "OWNED_ROUTES",
    "OWNER_STATUS",
    "POSITIONS",
    "PROPOSAL",
    "QUERIES",
    "REVIEW_BRIEF",
    "assert_cannot_reach",
    "send",
]
