"""The marker scan: what it catches, what it skips, and that this tree passes it."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

from groundscribe.paths import repo_root


def _load() -> ModuleType:
    path = repo_root() / "scripts" / "check_no_workarounds.py"
    spec = importlib.util.spec_from_file_location("check_no_workarounds", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


scan = _load()


def test_the_repository_is_clean() -> None:
    assert scan.find_markers(repo_root()) == []
    assert scan.main() == 0


def test_every_marker_is_caught_whatever_its_case(tmp_path: Path) -> None:
    lines = [marker.swapcase() for marker in scan.MARKERS]
    (tmp_path / "notes.md").write_text("\n".join(["clean line", *lines]), encoding="utf-8")

    hits = scan.find_markers(tmp_path)

    assert len(hits) >= len(scan.MARKERS)
    assert hits[0].startswith("notes.md:2: ")
    assert {hit.rsplit(": ", 1)[1] for hit in hits} == set(scan.MARKERS)


def test_skipped_places_are_not_scanned(tmp_path: Path) -> None:
    marker = scan.MARKERS[0]
    for directory in (".git", "node_modules", ".venv", "design"):
        (tmp_path / directory / "nested").mkdir(parents=True)
        (tmp_path / directory / "nested" / "file.txt").write_text(marker, encoding="utf-8")
    for name in ("PLAN.md", "app-description.md", "uv.lock", "package-lock.json"):
        (tmp_path / name).write_text(marker, encoding="utf-8")
    (tmp_path / "check_no_workarounds.py").write_text(marker, encoding="utf-8")
    (tmp_path / "image.bin").write_bytes(b"\xff\xfe\x00" + marker.encode())

    assert scan.find_markers(tmp_path) == []


def test_a_hit_fails_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    marker = scan.MARKERS[0]
    (tmp_path / "frontend").mkdir()
    (tmp_path / "frontend" / "client.ts").write_text(f"// {marker}\n", encoding="utf-8")
    monkeypatch.setattr(scan, "ROOT", tmp_path)

    assert scan.main() == 1
    assert f"frontend/client.ts:1: {marker}" in capsys.readouterr().err
