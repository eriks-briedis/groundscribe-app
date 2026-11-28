"""The API contract: generated from the app, committed, and kept in step."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from groundscribe.api.app import DESCRIPTION, TITLE, VERSION
from groundscribe.api.openapi import build_schema, contract_app, contract_path, export_schema


def test_the_schema_names_the_product_and_its_version() -> None:
    info = build_schema(contract_app())["info"]

    assert (info["title"], info["version"], info["description"]) == (TITLE, VERSION, DESCRIPTION)


def test_health_is_in_the_contract_with_its_response_shape() -> None:
    schema = build_schema(contract_app())

    ok = schema["paths"]["/health"]["get"]["responses"]["200"]
    assert ok["content"]["application/json"]["schema"] == {"$ref": "#/components/schemas/Health"}
    assert set(schema["components"]["schemas"]["Health"]["properties"]) == {"status", "version"}


def test_the_contract_app_describes_but_does_not_serve() -> None:
    app = contract_app()

    assert TestClient(app).get("/health").status_code == 200
    with pytest.raises(RuntimeError, match="described, not served"):
        app.state.runtime_factory()


def test_exporting_writes_sorted_json_with_a_trailing_newline(tmp_path: Path) -> None:
    app = contract_app()

    written = export_schema(app, tmp_path / "nested" / "openapi.json")

    text = written.read_text(encoding="utf-8")
    assert text.endswith("}\n")
    assert json.loads(text) == build_schema(app)
    assert text == json.dumps(build_schema(app), indent=2, sort_keys=True) + "\n"


def test_the_checked_in_contract_matches_the_app() -> None:
    checked_in = contract_path()
    assert checked_in is not None
    committed = json.loads(checked_in.read_text(encoding="utf-8"))

    assert committed == build_schema(contract_app()), (
        "contracts/openapi.json is stale: run `groundscribe contracts export`"
    )
