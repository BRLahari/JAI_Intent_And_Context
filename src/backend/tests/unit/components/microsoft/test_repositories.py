"""Tests for the Microsoft connector repository against SQLModel persistence models."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from langflow.services.database.models.microsoft_connector import (
    MicrosoftAuditLog,
    MicrosoftConfirmation,
    MicrosoftConnection,
    MicrosoftTokenRecord,
)
from lfx.components.microsoft._shared.confirmation import ConfirmationStatus
from lfx.components.microsoft._shared.schemas import ConnectionStatus
from lfx.components.microsoft.connector_service.repositories import (
    MicrosoftConnectorRepository,
    MicrosoftConnectorRepositoryModels,
)
from sqlmodel import Session, SQLModel, create_engine

if TYPE_CHECKING:
    from collections.abc import Iterator

MICROSOFT_TABLES = [
    MicrosoftConnection.__table__,
    MicrosoftTokenRecord.__table__,
    MicrosoftConfirmation.__table__,
    MicrosoftAuditLog.__table__,
]


@pytest.fixture
def session() -> Iterator[Session]:
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine, tables=MICROSOFT_TABLES)
    with Session(engine) as db_session:
        yield db_session


@pytest.fixture
def repository(session: Session) -> MicrosoftConnectorRepository:
    return MicrosoftConnectorRepository(
        session,
        models=MicrosoftConnectorRepositoryModels(
            connection=MicrosoftConnection,
            token_record=MicrosoftTokenRecord,
            confirmation=MicrosoftConfirmation,
            audit_log=MicrosoftAuditLog,
        ),
    )


@pytest.mark.asyncio
async def test_connection_create_get_and_status_update(repository: MicrosoftConnectorRepository):
    connection_id = "mconn_test_connection_status"
    user_id = uuid4()

    created = await repository.create_connection(
        connection_id=connection_id,
        user_id=user_id,
        tenant_id="tenant-test",
        microsoft_user_id="microsoft-user-test",
        user_principal_name="builder@example.com",
        granted_scopes=["User.Read"],
    )

    assert created.connection_id == connection_id
    assert created.status == ConnectionStatus.PENDING.value

    fetched = await repository.get_connection(connection_id)
    assert fetched is not None
    assert fetched.connection_id == connection_id
    assert fetched.user_id == user_id

    active = await repository.update_connection_status(connection_id, ConnectionStatus.ACTIVE)
    assert active is not None
    assert active.status == ConnectionStatus.ACTIVE.value

    revoked_at = datetime.now(timezone.utc)
    revoked = await repository.update_connection_status(
        connection_id,
        ConnectionStatus.REVOKED,
        revoked_at=revoked_at,
    )
    assert revoked is not None
    assert revoked.status == ConnectionStatus.REVOKED.value
    assert revoked.revoked_at == revoked_at.replace(tzinfo=None)


@pytest.mark.asyncio
async def test_save_and_get_refresh_token_record_uses_placeholder_secret(repository: MicrosoftConnectorRepository):
    connection_id = "mconn_test_token"
    token_placeholder = "encrypted-refresh-token-placeholder"  # noqa: S105
    expires_at = datetime.now(timezone.utc) + timedelta(hours=1)

    token_record = await repository.save_refresh_token(
        connection_id,
        encrypted_refresh_token=token_placeholder,
        access_token_expires_at=expires_at,
        scope_snapshot=["User.Read", "Mail.Read"],
    )

    assert token_record.connection_id == connection_id
    assert token_record.encrypted_refresh_token == token_placeholder
    assert token_record.access_token_expires_at == expires_at.replace(tzinfo=None)

    fetched = await repository.get_token_record(connection_id)
    assert fetched is not None
    assert fetched.encrypted_refresh_token == token_placeholder
    assert fetched.scope_snapshot == ["User.Read", "Mail.Read"]


@pytest.mark.asyncio
async def test_confirmation_status_transitions(repository: MicrosoftConnectorRepository):
    confirmation_id = "mconf_test_status_flow"

    confirmation = await repository.create_confirmation(
        confirmation_id=confirmation_id,
        connection_id="mconn_test_confirmation",
        operation="mail.send",
        risk_level="write_high",
        payload_hash="payload-hash-placeholder",
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        preview={"recipient": "recipient@example.com"},
    )

    assert confirmation.status == ConfirmationStatus.PENDING.value

    approved = await repository.approve_confirmation(confirmation_id)
    assert approved is not None
    assert approved.status == ConfirmationStatus.APPROVED.value

    consumed = await repository.consume_confirmation(confirmation_id)
    assert consumed is not None
    assert consumed.status == ConfirmationStatus.CONSUMED.value
    assert consumed.consumed_at is not None


@pytest.mark.asyncio
async def test_audit_log_create_and_filter_by_connection_or_operation(repository: MicrosoftConnectorRepository):
    target_connection_id = "mconn_test_audit_target"
    other_connection_id = "mconn_test_audit_other"
    user_id = uuid4()

    target_audit = await repository.create_audit_log(
        audit_id="maudit_test_target",
        connection_id=target_connection_id,
        user_id=user_id,
        tenant_id="tenant-test",
        application="Outlook",
        operation="mail.send",
        service="graph",
        api_family="graph_rest",
        risk_level="write_high",
        success=True,
        request_hash="target-request-hash",
    )
    await repository.create_audit_log(
        audit_id="maudit_test_other",
        connection_id=other_connection_id,
        user_id=user_id,
        tenant_id="tenant-test",
        application="Teams",
        operation="chat.read",
        service="graph",
        api_family="graph_rest",
        risk_level="read_low",
        success=True,
        request_hash="other-request-hash",
    )

    assert target_audit.audit_id == "maudit_test_target"
    assert target_audit.status == "success"

    by_connection = await repository.list_audit_logs(connection_id=target_connection_id)
    assert [audit.audit_id for audit in by_connection] == ["maudit_test_target"]

    by_operation = await repository.list_audit_logs(operation="chat.read")
    assert [audit.audit_id for audit in by_operation] == ["maudit_test_other"]
