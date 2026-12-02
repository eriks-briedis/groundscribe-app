"""What the account tests share: a clock, cheap hashing, a runtime and a browser."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import httpx2
from argon2 import PasswordHasher
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from groundscribe.accounts.enums import Role
from groundscribe.accounts.models import User
from groundscribe.accounts.passwords import Passwords
from groundscribe.accounts.settings import AccountSettings
from groundscribe.api.csrf import CSRF_COOKIE, CSRF_HEADER, SAFE_METHODS
from groundscribe.app.runtime import Runtime
from groundscribe.privacy.encryption import SECRETS_KEY_NAME, KeyFileStore, SecretBox
from groundscribe.projects.models import Article, Project
from groundscribe.prompts import PromptStore
from groundscribe.storage.blob_store import BlobStore

#: The response a ``TestClient`` gives. Starlette's client is built on ``httpx2``, which is a
#: different library from the ``httpx`` the application's own model clients use: every helper
#: that returns what the application answered is annotated with this one name.
ClientResponse = httpx2.Response

START = datetime(2026, 3, 4, 12, 0, 0, tzinfo=UTC)

ADMIN_PASSWORD = "admin correct horse"
WRITER_PASSWORD = "writer battery staple"
WRITER_TWO_PASSWORD = "writer two paperclip"

CHROME_ON_MACOS = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
FIREFOX_ON_LINUX = "Mozilla/5.0 (X11; Linux x86_64; rv:127.0) Gecko/20100101 Firefox/127.0"


#: What ``GET /auth/status`` answers before anyone has set the installation up.
NEW_INSTALLATION = {
    "setup_required": True,
    "user": None,
    "session_idle_days": 14,
    "setup_link_hours": 72,
}


class SteppedClock:
    """A clock that moves only when a test moves it."""

    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


def cheap_passwords() -> Passwords:
    """Real argon2id at its smallest parameters, so a test sign-in is instant."""
    return Passwords(PasswordHasher(time_cost=1, memory_cost=8, parallelism=1))


def make_runtime(
    engine: Engine,
    root: Path,
    *,
    clock: SteppedClock | None = None,
    passwords: Passwords | None = None,
    account_settings: AccountSettings | None = None,
) -> Runtime:
    return Runtime(
        engine=engine,
        blobs=BlobStore(root / "blobs"),
        prompts=PromptStore(root / "prompts"),
        secrets=SecretBox(KeyFileStore(root / "keys", name=SECRETS_KEY_NAME)),
        clock=clock or SteppedClock(),
        passwords=passwords or cheap_passwords(),
        account_settings=account_settings or AccountSettings(),
    )


def add_user(session: Session, user_id: str, *, role: Role = Role.USER) -> User:
    """A user row with ``user_id`` as both id and sign-in name: an owner for other rows."""
    user = User(id=user_id, login=user_id, display_name=user_id, role=role, created_at=START)
    session.add(user)
    session.flush()
    return user


def add_project(session: Session, project_id: str, *, owner_id: str) -> Project:
    """A bare project row with ``project_id`` as its id: something for other rows to name."""
    project = Project(
        id=project_id,
        user_id=owner_id,
        title=project_id,
        title_is_custom=True,
        created_at=START,
        updated_at=START,
    )
    session.add(project)
    session.flush()
    return project


def add_article(session: Session, article_id: str, *, project_id: str) -> Article:
    """A bare article row with ``article_id`` as its id, in the project: something for other
    rows to name. It has no revision."""
    article = Article(
        id=article_id,
        project_id=project_id,
        title=article_id,
        title_is_custom=False,
        created_at=START,
        updated_at=START,
        document_etag="",
    )
    session.add(article)
    session.flush()
    return article


class Browser:
    """One browser talking to the app: its own cookies, and the CSRF header a page sends."""

    def __init__(
        self,
        app: FastAPI,
        *,
        user_agent: str = CHROME_ON_MACOS,
        base_url: str = "http://testserver",
        raise_server_exceptions: bool = True,
    ) -> None:
        self.http = TestClient(
            app,
            base_url=base_url,
            headers={"user-agent": user_agent},
            raise_server_exceptions=raise_server_exceptions,
        )
        #: Every response this browser has received, for tests that audit them all.
        self.history: list[ClientResponse] = []

    def request(self, method: str, path: str, **kwargs: Any) -> ClientResponse:
        headers = dict(kwargs.pop("headers", None) or {})
        if method not in SAFE_METHODS and CSRF_HEADER not in headers:
            headers[CSRF_HEADER] = self.csrf_token()
        response: ClientResponse = self.http.request(method, path, headers=headers, **kwargs)
        self.history.append(response)
        return response

    def get(self, path: str, **kwargs: Any) -> ClientResponse:
        return self.request("GET", path, **kwargs)

    def post(self, path: str, **kwargs: Any) -> ClientResponse:
        return self.request("POST", path, **kwargs)

    def put(self, path: str, **kwargs: Any) -> ClientResponse:
        return self.request("PUT", path, **kwargs)

    def patch(self, path: str, **kwargs: Any) -> ClientResponse:
        return self.request("PATCH", path, **kwargs)

    def delete(self, path: str, **kwargs: Any) -> ClientResponse:
        return self.request("DELETE", path, **kwargs)

    def csrf_token(self) -> str:
        """The CSRF cookie, fetched the way the web app does if it is not there yet."""
        if CSRF_COOKIE not in self.http.cookies:
            self.http.get("/auth/status")
        return str(self.http.cookies[CSRF_COOKIE])

    def setup_admin(self, *, password: str = ADMIN_PASSWORD) -> dict[str, Any]:
        response = self.post(
            "/setup/admin", json={"display_name": "Admin", "login": "admin", "password": password}
        )
        assert response.status_code == 201, response.text
        return dict(response.json())

    def create_user(
        self, login: str = "writer", display_name: str = "Writer", role: str = "user"
    ) -> dict[str, Any]:
        """As an administrator: a new account, returned with its one-time setup token."""
        response = self.post(
            "/admin/users", json={"display_name": display_name, "login": login, "role": role}
        )
        assert response.status_code == 201, response.text
        return dict(response.json())

    def use_setup_link(self, token: str, password: str) -> ClientResponse:
        return self.post(f"/setup/tokens/{token}", json={"password": password})

    def sign_in(self, login: str, password: str) -> ClientResponse:
        return self.post("/auth/sign-in", json={"login": login, "password": password})

    def user(self) -> dict[str, Any] | None:
        """Who the server says this browser is signed in as."""
        user: dict[str, Any] | None = self.get("/auth/status").json()["user"]
        return user


def enrol(
    admin: Browser,
    browser: Browser,
    *,
    login: str = "writer",
    display_name: str = "Writer",
    password: str = WRITER_PASSWORD,
    role: str = "user",
) -> dict[str, Any]:
    """Create an account as ``admin`` and set its password in ``browser``, signing it in."""
    created = admin.create_user(login, display_name, role)
    response = browser.use_setup_link(created["setup_token"], password)
    assert response.status_code == 200, response.text
    return dict(response.json())


def set_cookies(response: httpx.Response | ClientResponse) -> dict[str, str]:
    """The response's ``Set-Cookie`` headers, lowercased, by cookie name."""
    return {
        header.partition("=")[0]: header.lower()
        for header in response.headers.get_list("set-cookie")
    }


__all__ = [
    "ADMIN_PASSWORD",
    "CHROME_ON_MACOS",
    "FIREFOX_ON_LINUX",
    "NEW_INSTALLATION",
    "START",
    "WRITER_PASSWORD",
    "WRITER_TWO_PASSWORD",
    "Browser",
    "ClientResponse",
    "SteppedClock",
    "add_article",
    "add_project",
    "add_user",
    "cheap_passwords",
    "enrol",
    "make_runtime",
    "set_cookies",
]
