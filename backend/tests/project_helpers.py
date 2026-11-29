"""What the project tests share: the routes as a writer's browser calls them."""

from __future__ import annotations

from typing import Any

from account_helpers import Browser, ClientResponse
from groundscribe.document import Document


def create_project(browser: Browser, **body: Any) -> dict[str, Any]:
    response = browser.post("/projects", json=body)
    assert response.status_code == 201, response.text
    return dict(response.json())


def open_document(browser: Browser, project_id: str) -> dict[str, Any]:
    response = browser.get(f"/projects/{project_id}/document")
    assert response.status_code == 200, response.text
    return dict(response.json())


def save(
    browser: Browser, project_id: str, document: Document, base_etag: str, **flags: bool
) -> ClientResponse:
    return browser.put(
        f"/projects/{project_id}/document",
        json={"document": document, "base_etag": base_etag, **flags},
    )


def saved(
    browser: Browser, project_id: str, document: Document, base_etag: str, **flags: bool
) -> dict[str, Any]:
    """A save that must succeed."""
    response = save(browser, project_id, document, base_etag, **flags)
    assert response.status_code == 200, response.text
    return dict(response.json())


def revisions(browser: Browser, project_id: str) -> list[dict[str, Any]]:
    response = browser.get(f"/projects/{project_id}/revisions")
    assert response.status_code == 200, response.text
    return list(response.json())


__all__ = ["create_project", "open_document", "revisions", "save", "saved"]
