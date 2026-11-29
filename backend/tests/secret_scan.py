"""Looking for secrets everywhere a run could have left one.

One value is planted per kind of secret, a scenario is run, and every place its
output can end up is read: the log, each response's body and headers, every row
of every table, every stored blob and what a command printed. Each secret is
looked for as written and in the other forms it is commonly met in, so a leak
that went through an encoder is found too.

A secret may appear in the places it belongs, named by :attr:`Secret.homes`; it
is looked for in all the others. What the code promises about a key is that no
part of it is ever shown, so a key is also looked for as the first and the last
eight characters of it.
"""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, quote_plus

from sqlalchemy import select

from account_helpers import Browser, ClientResponse
from groundscribe.accounts.models import AccessKey, SetupToken, User, UserSession
from groundscribe.api.csrf import CSRF_COOKIE
from groundscribe.api.session_cookie import SESSION_COOKIE
from groundscribe.app.runtime import Runtime
from groundscribe.db import Base
from log_helpers import Captured

#: The planted values. Each says what it is, and none has the shape of a real credential.
#: The key has the characters an endpoint that quotes a request escapes, and a head and
#: a tail that appear nowhere else.
MODEL_KEY = "Xq7vK2mP-sentinel-model-key+Zq/9f3a7c1e-R4n8Wt3Z"
ACCOUNT_PASSWORD = "sentinel-account-password-Hk3pQ9vL"
CHANGED_PASSWORD = "sentinel-changed-password-Jm8sRx2W"
ENDPOINT_USER = "sentinel-endpoint-user"
ENDPOINT_PASSWORD = "sentinel-endpoint-password-Bt5nYc4D"
DATABASE_PASSWORD = "sentinel-database-password-Gw6zUe1F"

#: How much of a key a display may show: none. A fragment is looked for as well.
FRAGMENT = 8

#: The places a secret may be, as patterns for the name of the place.
IN_THE_DATABASE_AS_A_HASH = (r"db:(users|sessions|setup_tokens|access_keys)$",)
WHERE_A_LINK_IS_ISSUED = (
    r"http body: POST /admin/users #\d+$",
    r"http body: POST /admin/users/\w+/reset #\d+$",
    r"cli: users reset \w+$",
)
WHERE_AN_ACCESS_KEY_IS_MADE = (r"http body: POST /settings/access-keys #\d+$",)


@dataclass(frozen=True)
class Secret:
    """One planted or harvested value, and the places it is allowed to be.

    ``homes`` are patterns for the names of those places (see :meth:`Evidence.sinks`).
    """

    kind: str
    value: str
    homes: tuple[str, ...] = ()
    fragments: bool = False

    def spellings(self) -> dict[str, str]:
        """Every form the value is looked for in, by what to call it."""
        raw = self.value.encode()
        bearer = f"Bearer {self.value}"
        found = {
            "as written": self.value,
            "url-encoded": quote(self.value, safe=""),
            "url-encoded with plus": quote_plus(self.value),
            "json-escaped": json.dumps(self.value)[1:-1],
            "base64": base64.b64encode(raw).decode(),
            "url-safe base64": base64.urlsafe_b64encode(raw).decode(),
            "hex": raw.hex(),
            # A sign-in name is stored lower-cased, so a password typed as one is too.
            "lower-cased": self.value.lower(),
            "bearer": bearer,
            "base64 of bearer": base64.b64encode(bearer.encode()).decode(),
        }
        if self.fragments:
            found["first characters"] = self.value[:FRAGMENT]
            found["last characters"] = self.value[-FRAGMENT:]
        return found


@dataclass(frozen=True)
class Leak:
    """A secret found where it may not be."""

    sink: str
    kind: str
    form: str

    def __str__(self) -> str:
        return f"{self.kind} ({self.form}) in {self.sink}"


def find_leaks(secrets: Iterable[Secret], sinks: Mapping[str, str]) -> list[Leak]:
    """Every place in ``sinks`` that holds a secret, in any form, outside its homes."""
    found: list[Leak] = []
    for secret in secrets:
        spellings = secret.spellings()
        for sink, text in sinks.items():
            if any(re.match(home, sink) for home in secret.homes):
                continue
            found += [Leak(sink, secret.kind, form) for form, s in spellings.items() if s in text]
    return found


_SET_COOKIE = re.compile(rf"^({re.escape(SESSION_COOKIE)}|{re.escape(CSRF_COOKIE)})=[^;]*")


def _headers_of(response: ClientResponse) -> str:
    """The response's headers, without the two cookies that are meant to carry a token."""
    lines = []
    for name, value in response.headers.multi_items():
        if name.lower() == "set-cookie":
            value = _SET_COOKIE.sub(r"\1=<the cookie's own value>", value)
        lines.append(f"{name}: {value}")
    return "\n".join(lines)


def _cookie_values(response: ClientResponse) -> list[tuple[str, str | None]]:
    """The name and value of each cookie the response sets.

    A cookie that is being cleared is sent as an empty quoted string, which is no
    token: left as two quote marks, its hex form is four digits that any random id
    may happen to hold.
    """
    return [
        (header.partition("=")[0], header.partition("=")[2].partition(";")[0].strip('"'))
        for header in response.headers.get_list("set-cookie")
    ]


def _link_token_of(response: ClientResponse) -> str | None:
    """The one-time link token a response issued, if it issued one."""
    if not response.content or not response.headers.get("content-type", "").startswith(
        "application/json"
    ):
        return None
    body = response.json()
    token = body.get("setup_token") if isinstance(body, dict) else None
    return token if isinstance(token, str) else None


def _access_key_of(response: ClientResponse) -> str | None:
    """The access key a response made, if it made one."""
    request = response.request
    if (request.method, request.url.path) != ("POST", "/settings/access-keys"):
        return None
    key = response.json().get("key") if response.status_code == 201 else None
    return key if isinstance(key, str) else None


@dataclass
class Evidence:
    """What a scenario left behind, read from every place a secret could have gone."""

    runtime: Runtime
    captured: Captured
    #: The data directory: ``blobs/`` and ``keys/`` are under it.
    root: Path
    browsers: list[Browser] = field(default_factory=list)
    printed: dict[str, str] = field(default_factory=dict)

    def browse(self, browser: Browser) -> Browser:
        """Count everything this browser is answered as evidence."""
        self.browsers.append(browser)
        return browser

    def print_out(self, command: str, output: str) -> None:
        """Count what a command printed as evidence."""
        self.printed[f"cli: {command}"] = output

    def sinks(self) -> dict[str, str]:
        """Every place a secret could have gone, by name, as text."""
        found = {"log": self.captured.everything(), **self.printed}
        for browser in self.browsers:
            for number, response in enumerate(browser.history):
                where = f"{response.request.method} {response.request.url.path} #{number}"
                found[f"http body: {where}"] = response.text
                found[f"http headers: {where}"] = _headers_of(response)
        found.update(self._rows())
        for blob in sorted((self.root / "blobs").rglob("*")):
            if blob.is_file():
                found[f"blob: {blob.name}"] = blob.read_bytes().decode("utf-8", errors="replace")
        return found

    def _rows(self) -> dict[str, str]:
        with self.runtime.read_transaction() as session:
            return {
                f"db:{table.name}": json.dumps(
                    [dict(row) for row in session.execute(select(table)).mappings()], default=str
                )
                for table in Base.metadata.sorted_tables
            }

    def harvested(self) -> list[Secret]:
        """The secrets the run made itself: tokens, hashes and the server's own keys."""
        secrets: list[Secret] = []
        for browser in self.browsers:
            # What the browser holds now, and what it was handed on the way: the CSRF
            # cookie is first set by a request the browser makes for itself.
            cookies = {SESSION_COOKIE: "session token", CSRF_COOKIE: "CSRF token"}
            held = [(name, browser.http.cookies.get(name)) for name in cookies]
            for response in browser.history:
                held += _cookie_values(response)
                token = _link_token_of(response)
                if token is not None:
                    secrets.append(Secret("link token", token, WHERE_A_LINK_IS_ISSUED))
                key = _access_key_of(response)
                if key is not None:
                    secrets.append(Secret("access key", key, WHERE_AN_ACCESS_KEY_IS_MADE))
            secrets += [
                Secret(cookies[name], value) for name, value in held if name in cookies and value
            ]
        with self.runtime.read_transaction() as session:
            hashes = [
                *(value for value in session.scalars(select(User.password_hash)) if value),
                *session.scalars(select(UserSession.token_hash)),
                *session.scalars(select(SetupToken.token_hash)),
                *session.scalars(select(AccessKey.token_hash)),
            ]
        secrets += [Secret("stored hash", value, IN_THE_DATABASE_AS_A_HASH) for value in hashes]
        secrets += [
            Secret("server key material", text, fragments=True)
            for path in sorted((self.root / "keys").glob("*.key"))
            if (text := path.read_text(encoding="utf-8").strip())
        ]
        return secrets


def planted() -> list[Secret]:
    """The values every scenario plants, one per kind of secret it can."""
    return [
        Secret("model key", MODEL_KEY, fragments=True),
        Secret("password", ACCOUNT_PASSWORD),
        Secret("password", CHANGED_PASSWORD),
        Secret("endpoint user name", ENDPOINT_USER),
        Secret("endpoint password", ENDPOINT_PASSWORD),
        Secret("database password", DATABASE_PASSWORD),
    ]


def assert_nothing_leaked(evidence: Evidence, *, minimum_sinks: int = 10) -> None:
    """Fail, naming each place and form, if any secret is where it may not be.

    ``minimum_sinks`` stops a scan of nothing from passing: a scenario that
    produced no log, no response and no row has not been looked at.
    """
    sinks = evidence.sinks()
    assert len(sinks) >= minimum_sinks, f"only {len(sinks)} places were read"
    leaks = find_leaks([*planted(), *evidence.harvested()], sinks)
    assert not leaks, "\n".join(str(leak) for leak in leaks)


@dataclass
class Scene:
    """An installation set up with the planted password: its administrator and one writer."""

    evidence: Evidence
    admin: Browser
    writer: Browser
