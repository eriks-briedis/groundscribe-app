"""What the model-layer tests share: schemas, templates, and a wired generator."""

from __future__ import annotations

import itertools
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select

from account_helpers import add_article, add_project, add_user
from groundscribe.db import TransactionFactory
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.llm.fake import FakeLLMClient
from groundscribe.llm.generation import RepairPolicy, StructuredGenerator
from groundscribe.llm.target import ModelTarget
from groundscribe.paths import prompts_root
from groundscribe.prompts import PromptStore
from groundscribe.provenance import models
from groundscribe.provenance.recorder import ProvenanceRecorder
from groundscribe.provenance.redaction import Redactor
from groundscribe.storage.blob_store import BlobStore

FIXED_TIME = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)

#: The template every generation test renders, and so the default ``call_key``.
TEMPLATE = "summarise"


class Verdict(StrEnum):
    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"


class Assessment(BaseModel):
    """A small structured answer with an enum, so a wrong value is easy to script."""

    verdict: Verdict
    reason: str


VALID = {"verdict": "supported", "reason": "the source says so"}
INVALID_ENUM = {"verdict": "maybe", "reason": "unsure"}


def write_templates(root: Path) -> Path:
    """A prompt root holding the test template beside the shipped ladder prompts."""
    family = root / TEMPLATE
    family.mkdir(parents=True)
    (family / "metadata.yaml").write_text(
        f"template_id: {TEMPLATE}\ncurrent_version: v1\nversions:\n  v1:\n"
        "    system: You assess claims.\n    required_variables: [claim]\n",
        encoding="utf-8",
    )
    (family / "v1.jinja2").write_text("Assess this claim: {{ claim }}", encoding="utf-8")
    for shipped in prompts_root().iterdir():
        target = root / shipped.name
        target.mkdir()
        for file in shipped.iterdir():
            (target / file.name).write_text(file.read_text(encoding="utf-8"), encoding="utf-8")
    return root


@dataclass
class Harness:
    """A generator over the fake client, with everything a test asserts against."""

    client: FakeLLMClient
    generator: StructuredGenerator
    recorder: ProvenanceRecorder
    transaction: TransactionFactory
    blobs: BlobStore
    operation: models.Operation

    def target(self, **overrides: Any) -> ModelTarget:
        settings: dict[str, Any] = {
            "client": self.client,
            "api_type": "fake",
            "model": "fake-1",
            "structured_output_mode": StructuredOutputMode.NATIVE_SCHEMA,
        }
        return ModelTarget(**(settings | overrides))

    def invocations(self) -> list[models.ModelInvocation]:
        with self.transaction() as session:
            return list(
                session.scalars(
                    select(models.ModelInvocation).order_by(models.ModelInvocation.attempt_ordinal)
                )
            )

    def snapshot(self, snapshot_id: str | None) -> Any:
        """The JSON stored behind one of an invocation's snapshot references."""
        assert snapshot_id is not None
        with self.transaction() as session:
            row = session.get_one(ArtifactSnapshot, snapshot_id)
            return json.loads(self.blobs.get(row.content_hash))


def build_harness(
    transaction: TransactionFactory,
    tmp_path: Path,
    *,
    repair_policy: RepairPolicy | None = None,
    redactor: Redactor | None = None,
    client: FakeLLMClient | None = None,
) -> Harness:
    counter = itertools.count(1)
    blobs = BlobStore(tmp_path / "blobs")
    recorder = ProvenanceRecorder(
        transaction,
        blobs,
        redactor=redactor,
        clock=lambda: FIXED_TIME,
        id_factory=lambda: f"id-{next(counter)}",
    )
    generator = StructuredGenerator(
        recorder=recorder,
        prompts=PromptStore(write_templates(tmp_path / "prompts")),
        repair_policy=repair_policy,
    )
    with transaction() as session:
        add_user(session, "u1")
        add_project(session, "p1", owner_id="u1")
        add_article(session, "a1", project_id="p1")
    return Harness(
        client=client or FakeLLMClient(),
        generator=generator,
        recorder=recorder,
        transaction=transaction,
        blobs=blobs,
        operation=recorder.start_operation(
            kind="check_claims", user_id="u1", project_id="p1", article_id="a1"
        ),
    )
