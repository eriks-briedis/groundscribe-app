#!/usr/bin/env python
"""Fail if the repository mentions a way of reaching a model it must never use.

A model is reached only through an endpoint and a key its owner supplied. This
scan keeps anything else out of the tree: borrowed sign-ins, another tool's
credential files, consumer endpoints, identity strings. Each marker below names
one of those, case-insensitively; a hit anywhere in the repository fails the
check, whether it is code, a comment or documentation.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

MARKERS: tuple[str, ...] = (
    "auth.json",
    ".credentials.json",
    "oauth",
    "refresh_token",
    "codex",
    "chatgpt.com",
    "LLM_ROUTER",
    "You are Claude Code",
    "claudeAiOauth",
    "originator",
)

#: Directories never scanned: version control, dependencies, caches, build
#: output, local data, and the design export.
SKIPPED_DIRECTORIES = frozenset(
    {
        ".git",
        ".venv",
        "node_modules",
        "design",
        "var",
        "dist",
        "build",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".hypothesis",
        "htmlcov",
        "playwright-report",
    }
)

#: Files never scanned: local planning notes, the product description, lock
#: files, and this list of markers.
SKIPPED_FILES = frozenset(
    {
        "PLAN.md",
        "app-description.md",
        "uv.lock",
        "package-lock.json",
        Path(__file__).name,
    }
)


def scanned_files(root: Path) -> Iterator[Path]:
    """Every file under ``root`` the scan covers, in a stable order."""
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if SKIPPED_DIRECTORIES.intersection(relative.parts[:-1]):
            continue
        if path.is_file() and path.name not in SKIPPED_FILES:
            yield path


def find_markers(root: Path) -> list[str]:
    """One ``path:line: marker`` entry per hit under ``root``."""
    hits: list[str] = []
    lowered = [(marker, marker.lower()) for marker in MARKERS]
    for path in scanned_files(root):
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            # Binary or unreadable: nothing a person wrote as text.
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            folded = line.lower()
            hits.extend(
                f"{path.relative_to(root)}:{number}: {marker}"
                for marker, needle in lowered
                if needle in folded
            )
    return hits


def main() -> int:
    hits = find_markers(ROOT)
    if hits:
        print("forbidden markers found:", file=sys.stderr)
        print("\n".join(hits), file=sys.stderr)
        return 1
    print("no forbidden markers found")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
