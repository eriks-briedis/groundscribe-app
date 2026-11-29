"""A whole life of access keys, searched everywhere a key could have been left.

Keys are made, used over the protocol, refused when wrong, revoked and stopped by
disabling an account. Then every log record, every response, every row of every
table and every stored blob is read, and a key may be only where it belongs: in
the response that made it, and as its hash in its own column.
"""

from __future__ import annotations

from collections.abc import Callable

from account_helpers import Browser
from groundscribe.accounts.tokens import hash_token
from mcp_helpers import ACCEPT, Agent, serving
from secret_scan import (
    IN_THE_DATABASE_AS_A_HASH,
    WHERE_AN_ACCESS_KEY_IS_MADE,
    Scene,
    Secret,
    assert_nothing_leaked,
    find_leaks,
)

NOTES = "# Run\n\nSuite: retrieval-v2. 6 of 10 tests passed.\n"


def _lifecycle(scene: Scene, agent_browser: Browser) -> list[str]:
    """What people and programs do with keys; the keys it made."""
    admin, writer = scene.admin, scene.writer
    made = [writer.post("/settings/access-keys", json={"name": name}).json() for name in "ab"]
    keys = [made[0]["key"], made[1]["key"]]
    first, second = Agent(agent_browser, keys[0]), Agent(agent_browser, keys[1])

    project = first.call("create_project", title="Article").data["id"]
    previewed = first.call(
        "preview_source_import",
        project_id=project,
        sources=[{"title": "Notes", "content": NOTES, "origin": "docs/notes.md"}],
    )
    first.call("commit_source_import", import_id=previewed.data["import_id"])
    first.call("list_sources", project_id=project)
    uploaded = first.upload("results.csv", b"suite,passed\nretrieval-v2,6\n")
    assert uploaded.status_code == 201

    # What a person or a program does wrong: a key that is not one, one as the wrong thing, none.
    agent_browser.http.post(
        "/mcp", json={}, headers={"Authorization": "Bearer gsk_not-a-key", "Accept": ACCEPT}
    )
    agent_browser.http.get("/projects", headers={"Authorization": f"Bearer {keys[0]}"})
    agent_browser.http.post("/mcp", json={}, headers={"Authorization": keys[1]})
    first.rpc("tools/call", {"name": "no_such_tool", "arguments": {}})

    writer.get("/settings/access-keys")
    writer.delete(f"/settings/access-keys/{made[1]['id']}")
    second.rpc("tools/list")
    writer_id = writer.user()["id"]  # type: ignore[index]
    admin.post(f"/admin/users/{writer_id}/disable")
    first.rpc("tools/list")
    admin.post(f"/admin/users/{writer_id}/enable")
    return keys


def test_an_access_key_is_only_ever_in_the_response_that_made_it_and_as_a_hash(
    scene: Scene, new_browser: Callable[..., Browser]
) -> None:
    with serving(scene.evidence.browse(new_browser())) as agent_browser:
        keys = _lifecycle(scene, agent_browser)

    assert len(keys) == 2
    assert_nothing_leaked(scene.evidence, minimum_sinks=50)


def test_the_sweep_would_find_a_key_in_a_log_a_body_or_a_row_and_lets_it_stay_where_made() -> None:
    key = "gsk_" + "Zk3mQ9vLsentinel-access-key-Bt5nYc4D"
    secret = Secret("access key", key, WHERE_AN_ACCESS_KEY_IS_MADE)
    hashed = Secret("stored hash", hash_token(key), IN_THE_DATABASE_AS_A_HASH)

    leaks = find_leaks(
        [secret, hashed],
        {
            "log": f"a request carried {key}",
            "http body: GET /settings/access-keys #3": f'{{"key": "{key}"}}',
            "http headers: GET /settings/access-keys #3": f"Authorization: Bearer {key}",
            "db:access_keys": f'[{{"token_hash": "{hash_token(key)}"}}]',
            "db:jobs": f"{hash_token(key)}",
            "http body: POST /settings/access-keys #1": f'{{"key": "{key}"}}',
        },
    )

    assert {(leak.sink, leak.kind) for leak in leaks} == {
        ("log", "access key"),
        ("http body: GET /settings/access-keys #3", "access key"),
        ("http headers: GET /settings/access-keys #3", "access key"),
        ("db:jobs", "stored hash"),
    }
