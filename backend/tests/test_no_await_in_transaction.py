"""No transaction is open across an ``await``: a slow call never holds the database."""

from __future__ import annotations

import ast
from pathlib import Path

import groundscribe

SOURCE = Path(groundscribe.__file__).parent


def _awaits_inside_a_transaction(path: Path, root: Path) -> list[str]:
    """Where the file awaits inside a ``with`` that opens a transaction, as ``file:line``."""
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.With | ast.AsyncWith):
            continue
        if not any("transaction" in ast.unparse(item.context_expr) for item in node.items):
            continue
        for inner in ast.walk(node):
            if inner is not node and isinstance(inner, ast.Await | ast.AsyncFor | ast.AsyncWith):
                found.append(f"{path.relative_to(root)}:{inner.lineno}")
    return found


def test_no_code_awaits_while_it_holds_a_transaction_open() -> None:
    found = [
        line
        for path in sorted(SOURCE.rglob("*.py"))
        for line in _awaits_inside_a_transaction(path, SOURCE)
    ]

    assert found == []


def test_the_check_notices_an_await_inside_a_transaction(tmp_path: Path) -> None:
    broken = tmp_path / "broken.py"
    broken.write_text(
        "async def run(context):\n"
        "    with context.transaction() as session:\n"
        "        await call_the_model(session)\n"
        "    with context.transaction() as session:\n"
        "        session.commit()\n",
        encoding="utf-8",
    )

    assert _awaits_inside_a_transaction(broken, tmp_path) == ["broken.py:3"]
