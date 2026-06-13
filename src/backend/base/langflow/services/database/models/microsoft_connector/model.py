"""Database models for Microsoft connector connections, tokens, confirmations, and audit events."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import JSON, Boolean, DateTime, Index
from sqlmodel import Column, Field, SQLModel, Text, func


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class MicrosoftConnection(SQLModel, table=True):  # type: ignore[call-arg]
    """Persistent Microsoft connector account authorization state."""

    __tablename__ = "microsoft_connection"
    __table_args__ = (Index("ix_microsoft_connection_created_at", "created_at"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    connection_id: str = Field(index=True, unique=True, nullable=False)
    user_id: UUID = Field(index=True, nullable=False)
    tenant_id: str = Field(index=True, nullable=False)
    microsoft_user_id: str = Field(index=True, nullable=False)
    user_principal_name: str = Field(index=True, nullable=False)
    provider: str = Field(default="microsoft", index=True, nullable=False)
    status: str = Field(index=True, nullable=False)
    granted_scopes: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False, default=list),
    )
    admin_consent_granted: bool = Field(
        default=False,
        sa_column=Column(Boolean, nullable=False, default=False),
    )
    created_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), nullable=False),
    )
    updated_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False),
    )
    expires_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))
    revoked_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))
    metadata_: dict[str, Any] = Field(
        default_factory=dict,
        alias="metadata",
        sa_column=Column("metadata", JSON, nullable=False, default=dict),
    )


class MicrosoftConnectionSlot(SQLModel, table=True):  # type: ignore[call-arg]
    """Per-user flow slot binding for Microsoft connections."""

    __tablename__ = "microsoft_connection_slot"
    __table_args__ = (
        Index("ix_microsoft_connection_slot_user_flow_slot_status", "user_id", "flow_id", "connection_slot", "status"),
        Index("ix_microsoft_connection_slot_created_at", "created_at"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(index=True, nullable=False)
    flow_id: str = Field(index=True, nullable=False)
    connection_slot: str = Field(default="default", index=True, nullable=False)
    connection_id: str = Field(index=True, nullable=False)
    status: str = Field(default="active", index=True, nullable=False)
    created_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), nullable=False),
    )
    updated_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False),
    )
    superseded_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))
    metadata_: dict[str, Any] = Field(
        default_factory=dict,
        alias="metadata",
        sa_column=Column("metadata", JSON, nullable=False, default=dict),
    )


class MicrosoftTokenRecord(SQLModel, table=True):  # type: ignore[call-arg]
    """Encrypted Microsoft refresh token metadata for a connector connection."""

    __tablename__ = "microsoft_token_record"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    connection_id: str = Field(index=True, nullable=False)
    encrypted_refresh_token: str = Field(sa_column=Column(Text, nullable=False))
    access_token_expires_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )
    token_type: str = Field(default="Bearer", nullable=False)
    scope_snapshot: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False, default=list),
    )
    created_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), nullable=False),
    )
    updated_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False),
    )


class MicrosoftConfirmation(SQLModel, table=True):  # type: ignore[call-arg]
    """User confirmation record for Microsoft connector operations."""

    __tablename__ = "microsoft_confirmation"
    __table_args__ = (Index("ix_microsoft_confirmation_created_at", "created_at"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    confirmation_id: str = Field(index=True, unique=True, nullable=False)
    connection_id: str = Field(index=True, nullable=False)
    operation: str = Field(index=True, nullable=False)
    risk_level: str = Field(index=True, nullable=False)
    payload_hash: str = Field(index=True, nullable=False)
    preview: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON, nullable=False, default=dict),
    )
    status: str = Field(index=True, nullable=False)
    expires_at: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False))
    consumed_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))
    created_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), nullable=False),
    )
    updated_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False),
    )
    context: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON, nullable=False, default=dict),
    )


class MicrosoftAuditLog(SQLModel, table=True):  # type: ignore[call-arg]
    """Append-only audit event for Microsoft connector operations."""

    __tablename__ = "microsoft_audit_log"
    __table_args__ = (Index("ix_microsoft_audit_log_created_at", "created_at"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    audit_id: str = Field(index=True, unique=True, nullable=False)
    connection_id: str = Field(index=True, nullable=False)
    user_id: UUID = Field(index=True, nullable=False)
    tenant_id: str = Field(index=True, nullable=False)
    application: str = Field(index=True, nullable=False)
    operation: str = Field(index=True, nullable=False)
    service: str = Field(index=True, nullable=False)
    api_family: str = Field(index=True, nullable=False)
    risk_level: str = Field(index=True, nullable=False)
    status: str = Field(index=True, nullable=False)
    request_hash: str = Field(index=True, nullable=False)
    response_status: int | None = Field(default=None, nullable=True)
    error_code: str | None = Field(default=None, index=True, nullable=True)
    error_message: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    context: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON, nullable=False, default=dict),
    )
    created_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), nullable=False),
    )
