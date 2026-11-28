"""The prompt store: versioned templates, rendered strictly, recorded completely."""

from __future__ import annotations

from pathlib import Path

import pytest

from groundscribe.prompts import (
    PromptStore,
    PromptTemplateError,
    RenderedPrompt,
    prompts_root,
)

METADATA = """
template_id: greet
description: A test template.
current_version: v2
versions:
  v1:
    system: You are terse.
    required_variables: [name]
    output_schema_version: 1
  v2:
    system: You are terse, {{ name }}.
    required_variables: [name]
    output_schema_version: 2
"""


@pytest.fixture
def store(tmp_path: Path) -> PromptStore:
    family = tmp_path / "greet"
    family.mkdir()
    (family / "metadata.yaml").write_text(METADATA, encoding="utf-8")
    (family / "v1.jinja2").write_text("Say hello to {{ name }}.", encoding="utf-8")
    (family / "v2.jinja2").write_text("Greet {{ name }} in one line.", encoding="utf-8")
    return PromptStore(tmp_path)


def test_rendering_captures_id_version_inputs_prompt_and_messages(store: PromptStore) -> None:
    rendered = store.render("greet", {"name": "Writer"}, version="v1")

    assert isinstance(rendered, RenderedPrompt)
    assert (rendered.template_id, rendered.version) == ("greet", "v1")
    assert rendered.variables == {"name": "Writer"}
    assert rendered.rendered_prompt == "Say hello to Writer."
    assert [(m.role, m.content) for m in rendered.messages] == [
        ("system", "You are terse."),
        ("user", "Say hello to Writer."),
    ]
    assert rendered.output_schema_version == 1


def test_the_system_message_is_rendered_too(store: PromptStore) -> None:
    rendered = store.render("greet", {"name": "Writer"}, version="v2")
    assert rendered.messages[0].content == "You are terse, Writer."


def test_omitting_the_version_uses_the_declared_current_one(store: PromptStore) -> None:
    rendered = store.render("greet", {"name": "Writer"})
    assert rendered.version == "v2"
    assert rendered.rendered_prompt == "Greet Writer in one line."


def test_changing_the_version_changes_the_recorded_version(store: PromptStore) -> None:
    first = store.render("greet", {"name": "Writer"}, version="v1").to_effective_request()
    second = store.render("greet", {"name": "Writer"}, version="v2").to_effective_request()

    assert (first.template_id, first.template_version) == ("greet", "v1")
    assert (second.template_id, second.template_version) == ("greet", "v2")
    assert first.rendered_prompt != second.rendered_prompt


def test_the_effective_request_carries_the_inputs_and_the_schema_version(
    store: PromptStore,
) -> None:
    request = store.render("greet", {"name": "Writer"}, version="v1").to_effective_request(
        provider_config={"temperature": 0.0},
        output_schema={"type": "object"},
    )

    assert request.template_variables == {"name": "Writer"}
    assert request.output_schema_version == 1
    assert request.output_schema == {"type": "object"}
    assert request.provider_config == {"temperature": 0.0}
    assert [m.role for m in request.messages] == ["system", "user"]


def test_a_missing_declared_variable_is_refused(store: PromptStore) -> None:
    with pytest.raises(PromptTemplateError, match="name"):
        store.render("greet", {}, version="v1")


def test_an_undeclared_variable_in_a_template_is_refused(tmp_path: Path) -> None:
    family = tmp_path / "typo"
    family.mkdir()
    (family / "metadata.yaml").write_text(
        "template_id: typo\ncurrent_version: v1\nversions:\n  v1:\n"
        "    required_variables: [name]\n",
        encoding="utf-8",
    )
    (family / "v1.jinja2").write_text("Hello {{ nmae }}.", encoding="utf-8")

    with pytest.raises(PromptTemplateError):
        PromptStore(tmp_path).render("typo", {"name": "Writer"})


def test_extra_variables_are_allowed_but_still_recorded(store: PromptStore) -> None:
    rendered = store.render("greet", {"name": "Writer", "unused": 3}, version="v1")
    assert rendered.variables == {"name": "Writer", "unused": 3}


def test_an_unknown_template_or_version_is_refused(store: PromptStore) -> None:
    with pytest.raises(PromptTemplateError, match="nosuch"):
        store.render("nosuch", {})
    with pytest.raises(PromptTemplateError, match="v9"):
        store.render("greet", {"name": "Writer"}, version="v9")


def test_a_declared_version_without_a_template_file_is_refused(tmp_path: Path) -> None:
    family = tmp_path / "half"
    family.mkdir()
    (family / "metadata.yaml").write_text(
        "template_id: half\ncurrent_version: v1\nversions:\n  v1: {}\n", encoding="utf-8"
    )

    with pytest.raises(PromptTemplateError, match="v1"):
        PromptStore(tmp_path).render("half", {})


def test_the_store_lists_the_versions_it_holds(store: PromptStore) -> None:
    assert store.versions("greet") == ("v1", "v2")


def test_the_shipped_prompts_load_and_render() -> None:
    store = PromptStore(prompts_root())

    feedback = store.render(
        "repair_feedback",
        {"validation_errors": ["items.0.kind: not a valid enumeration member"]},
    )
    repair = store.render(
        "repair",
        {
            "schema_name": "ItemSet",
            "output_schema": '{"type": "object"}',
            "previous_output": '{"items": [{"kind": "guess"}]}',
            "validation_errors": ["items.0.kind: not a valid enumeration member"],
        },
    )

    instructions = store.render(
        "json_schema_instructions",
        {"schema_name": "ItemSet", "output_schema": '{"type": "object"}'},
    )

    assert "items.0.kind" in feedback.rendered_prompt
    assert "ItemSet" in repair.rendered_prompt
    assert repair.messages[0].role == "system"
    assert '{"type": "object"}' in instructions.rendered_prompt
    assert [m.role for m in instructions.messages] == ["user"]


def test_metadata_that_disagrees_with_its_directory_is_refused(tmp_path: Path) -> None:
    family = tmp_path / "actual"
    family.mkdir()
    (family / "metadata.yaml").write_text(
        "template_id: other\ncurrent_version: v1\nversions:\n  v1: {}\n", encoding="utf-8"
    )
    (family / "v1.jinja2").write_text("hi", encoding="utf-8")

    with pytest.raises(PromptTemplateError, match="other"):
        PromptStore(tmp_path).render("actual", {})


def test_unreadable_metadata_is_refused(tmp_path: Path) -> None:
    family = tmp_path / "broken"
    family.mkdir()
    (family / "metadata.yaml").write_text(
        "template_id: broken\nversions: [1, 2\n", encoding="utf-8"
    )

    with pytest.raises(PromptTemplateError, match="broken"):
        PromptStore(tmp_path).render("broken", {})
