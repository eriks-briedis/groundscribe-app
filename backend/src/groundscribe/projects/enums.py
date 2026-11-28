"""Project enumerations, stored by value."""

from __future__ import annotations

from enum import StrEnum


class RevisionKind(StrEnum):
    """How a revision came to exist."""

    #: The project's first revision.
    CREATED = "created"
    #: Saved by the editor on its own, while the person was writing.
    AUTOSAVE = "autosave"
    #: The person pressed save.
    SAVED = "saved"
    #: A copy of an earlier revision, made current again.
    RESTORED = "restored"
    #: A draft written by a model.
    MODEL_DRAFT = "model_draft"
    #: Edits proposed by a model and accepted by the person.
    MODEL_EDIT = "model_edit"


__all__ = ["RevisionKind"]
