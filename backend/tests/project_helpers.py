"""What the project tests share: the routes as a writer's browser calls them.

A project is the dict ``POST /projects`` answered: its own fields and its first ``article``.
The routes of an article are under ``article_path(project)``, which names that first article,
or under ``article_path(project, article)`` for another one.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from account_helpers import Browser, ClientResponse
from groundscribe.document import Document


def create_project(browser: Browser, **body: Any) -> dict[str, Any]:
    response = browser.post("/projects", json=body)
    assert response.status_code == 201, response.text
    return dict(response.json())


def create_article(browser: Browser, project: Mapping[str, Any], **body: Any) -> dict[str, Any]:
    response = browser.post(f"/projects/{project['id']}/articles", json=body)
    assert response.status_code == 201, response.text
    return dict(response.json())


def article_path(project: Mapping[str, Any], article: Mapping[str, Any] | None = None) -> str:
    """The path of the project's first article, or of ``article`` in the project."""
    found = project["article"] if article is None else article
    return f"/projects/{project['id']}/articles/{found['id']}"


def open_document(
    browser: Browser, project: Mapping[str, Any], article: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    response = browser.get(f"{article_path(project, article)}/document")
    assert response.status_code == 200, response.text
    return dict(response.json())


def save(
    browser: Browser,
    project: Mapping[str, Any],
    document: Document,
    base_etag: str,
    *,
    article: Mapping[str, Any] | None = None,
    **flags: bool,
) -> ClientResponse:
    return browser.put(
        f"{article_path(project, article)}/document",
        json={"document": document, "base_etag": base_etag, **flags},
    )


def saved(
    browser: Browser,
    project: Mapping[str, Any],
    document: Document,
    base_etag: str,
    *,
    article: Mapping[str, Any] | None = None,
    **flags: bool,
) -> dict[str, Any]:
    """A save that must succeed."""
    response = save(browser, project, document, base_etag, article=article, **flags)
    assert response.status_code == 200, response.text
    return dict(response.json())


def revisions(
    browser: Browser, project: Mapping[str, Any], article: Mapping[str, Any] | None = None
) -> list[dict[str, Any]]:
    response = browser.get(f"{article_path(project, article)}/revisions")
    assert response.status_code == 200, response.text
    return list(response.json())


__all__ = [
    "article_path",
    "create_article",
    "create_project",
    "open_document",
    "revisions",
    "save",
    "saved",
]
