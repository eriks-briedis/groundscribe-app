"""The model connection and connection test tables."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON as JSONColumn
from sqlalchemy import Boolean, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from groundscribe.accounts.models import User
from groundscribe.db import Base, UTCDateTime, enum_column
from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.llm.factory import ApiType


class ModelConnection(Base):
    """The endpoint, key and model one user brings. A user has at most one.

    ``api_key_encrypted`` is the output of ``SecretBox.encrypt``, never the key.
    ``structured_output_mode``, ``streaming``, ``tested_at`` and ``test_report``
    are what a test found for exactly these settings; all four are null when
    none has been run since they last changed.
    """

    __tablename__ = "model_connections"
    __table_args__ = (UniqueConstraint("user_id", name="uq_model_connections_user_id"),)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey(User.id, name="fk_model_connections_user_id_users"), nullable=False
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    api_type: Mapped[ApiType] = mapped_column(enum_column(ApiType), nullable=False)
    base_url: Mapped[str] = mapped_column(String, nullable=False)
    api_key_encrypted: Mapped[str | None] = mapped_column(String, nullable=True)
    model: Mapped[str] = mapped_column(String, nullable=False)
    structured_output_mode: Mapped[StructuredOutputMode | None] = mapped_column(
        enum_column(StructuredOutputMode), nullable=True
    )
    streaming: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    tested_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    test_report: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)


class ConnectionTest(Base):
    """What one test found, kept for an hour so Save can attach it.

    ``fingerprint`` identifies the settings that were tested without holding
    the key: see :mod:`groundscribe.connections.fingerprint`. ``report`` has no
    model list.
    """

    __tablename__ = "connection_tests"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey(User.id, name="fk_connection_tests_user_id_users"), nullable=False, index=True
    )
    fingerprint: Mapped[str] = mapped_column(String, nullable=False)
    report: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False)
    structured_output_mode: Mapped[StructuredOutputMode | None] = mapped_column(
        enum_column(StructuredOutputMode), nullable=True
    )
    streaming: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)


__all__ = ["ConnectionTest", "ModelConnection"]
