from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from lfx.components.microsoft._shared.confirmation import ConfirmationStatus
from lfx.components.microsoft._shared.schemas import ConnectionStatus
from lfx.components.microsoft.connector_service.repositories import (
    ConfirmationTransitionError,
    MicrosoftConnectorRepository,
    MicrosoftConnectorRepositoryModels,
)
from sqlalchemy import JSON, Boolean, Column, DateTime, Integer, String, Text, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

Base = declarative_base()


class MicrosoftConnectionTestModel(Base):
    __tablename__ = "microsoft_connection_test"

    id = Column(Integer, primary_key=True)
    connection_id = Column(String, unique=True, nullable=False)
    user_id = Column(String, nullable=False)
    tenant_id = Column(String, nullable=False)
    microsoft_user_id = Column(String, nullable=False)
    user_principal_name = Column(String, nullable=False)
    provider = Column(String, nullable=False)
    status = Column(String, nullable=False)
    granted_scopes = Column(JSON, nullable=False, default=list)
    admin_consent_granted = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    metadata_ = Column("metadata", JSON, nullable=False, default=dict)


class MicrosoftTokenRecordTestModel(Base):
    __tablename__ = "microsoft_token_record_test"

    id = Column(Integer, primary_key=True)
    connection_id = Column(String, nullable=False)
    encrypted_refresh_token = Column(Text, nullable=False)
    access_token_expires_at = Column(DateTime(timezone=True), nullable=True)
    token_type = Column(String, nullable=False)
    scope_snapshot = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


class MicrosoftConfirmationTestModel(Base):
    __tablename__ = "microsoft_confirmation_test"

    id = Column(Integer, primary_key=True)
    confirmation_id = Column(String, unique=True, nullable=False)
    connection_id = Column(String, nullable=False)
    operation = Column(String, nullable=False)
    risk_level = Column(String, nullable=False)
    payload_hash = Column(String, nullable=False)
    preview = Column(JSON, nullable=False, default=dict)
    status = Column(String, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    consumed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    context = Column(JSON, nullable=False, default=dict)


class MicrosoftAuditLogTestModel(Base):
    __tablename__ = "microsoft_audit_log_test"

    id = Column(Integer, primary_key=True)
    audit_id = Column(String, unique=True, nullable=False)
    connection_id = Column(String, nullable=False)
    user_id = Column(String, nullable=False)
    tenant_id = Column(String, nullable=False)
    application = Column(String, nullable=False)
    operation = Column(String, nullable=False)
    service = Column(String, nullable=False)
    api_family = Column(String, nullable=False)
    risk_level = Column(String, nullable=False)
    status = Column(String, nullable=False)
    request_hash = Column(String, nullable=False)
    response_status = Column(Integer, nullable=True)
    error_code = Column(String, nullable=True)
    error_message = Column(Text, nullable=True)
    context = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


@pytest.fixture
def repository() -> MicrosoftConnectorRepository:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    models = MicrosoftConnectorRepositoryModels(
        connection=MicrosoftConnectionTestModel,
        token_record=MicrosoftTokenRecordTestModel,
        confirmation=MicrosoftConfirmationTestModel,
        audit_log=MicrosoftAuditLogTestModel,
    )
    return MicrosoftConnectorRepository(session, models=models)


@pytest.mark.asyncio
async def test_connection_and_refresh_token_lifecycle(repository: MicrosoftConnectorRepository) -> None:
    connection = await repository.create_connection(
        connection_id="conn_1",
        user_id="user_1",
        tenant_id="tenant_1",
        microsoft_user_id="ms_user_1",
        user_principal_name="user@example.com",
        granted_scopes=["Mail.Read"],
        metadata={"source": "unit-test"},
    )

    assert connection.status == ConnectionStatus.PENDING.value
    assert connection.metadata_ == {"source": "unit-test"}
    assert await repository.get_connection("conn_1") == connection

    updated = await repository.update_connection_status("conn_1", ConnectionStatus.ACTIVE)
    assert updated is not None
    assert updated.status == ConnectionStatus.ACTIVE.value

    encrypted_placeholder = "fake-encrypted-refresh-token"
    token_record = await repository.save_refresh_token(
        "conn_1",
        encrypted_refresh_token=encrypted_placeholder,
        scope_snapshot=["Mail.Read"],
    )
    assert token_record.encrypted_refresh_token == encrypted_placeholder

    replacement_placeholder = "fake-encrypted-refresh-token-v2"
    replacement = await repository.save_refresh_token(
        "conn_1",
        encrypted_refresh_token=replacement_placeholder,
    )
    assert replacement.id == token_record.id
    assert replacement.encrypted_refresh_token == replacement_placeholder
    assert (await repository.get_token_record("conn_1")).encrypted_refresh_token == replacement_placeholder


@pytest.mark.asyncio
async def test_confirmation_transitions_disallow_reusing_consumed_confirmation(
    repository: MicrosoftConnectorRepository,
) -> None:
    confirmation = await repository.create_confirmation(
        confirmation_id="conf_1",
        connection_id="conn_1",
        operation="mail.send",
        risk_level="high",
        payload_hash="payload-hash",
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    assert confirmation.status == ConfirmationStatus.PENDING.value
    assert await repository.get_confirmation("conf_1") == confirmation

    approved = await repository.approve_confirmation("conf_1")
    assert approved is not None
    assert approved.status == ConfirmationStatus.APPROVED.value
    assert approved.approved_at is not None

    consumed = await repository.consume_confirmation("conf_1")
    assert consumed is not None
    assert consumed.status == ConfirmationStatus.CONSUMED.value
    assert consumed.consumed_at is not None

    with pytest.raises(ConfirmationTransitionError):
        await repository.approve_confirmation("conf_1")

    with pytest.raises(ConfirmationTransitionError):
        await repository.consume_confirmation("conf_1")


@pytest.mark.asyncio
async def test_confirmation_must_be_approved_before_consume(repository: MicrosoftConnectorRepository) -> None:
    await repository.create_confirmation(
        confirmation_id="conf_2",
        connection_id="conn_1",
        operation="mail.send",
        risk_level="high",
        payload_hash="payload-hash",
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )

    with pytest.raises(ConfirmationTransitionError):
        await repository.consume_confirmation("conf_2")


@pytest.mark.asyncio
async def test_list_audit_logs_filters_and_orders_newest_first(repository: MicrosoftConnectorRepository) -> None:
    older = await repository.create_audit_log(
        audit_id="audit_older",
        connection_id="conn_1",
        user_id="user_1",
        tenant_id="tenant_1",
        application="outlook",
        operation="mail.read",
        service="graph",
        api_family="graph",
        risk_level="low",
        success=True,
        request_hash="hash_1",
    )
    older.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    repository.session.commit()

    newer = await repository.create_audit_log(
        audit_id="audit_newer",
        connection_id="conn_1",
        user_id="user_1",
        tenant_id="tenant_1",
        application="outlook",
        operation="mail.send",
        service="graph",
        api_family="graph",
        risk_level="high",
        success=False,
        request_hash="hash_2",
        error_code="denied",
        confirmation_id="conf_1",
    )
    newer.created_at = datetime(2026, 1, 2, tzinfo=timezone.utc)
    repository.session.commit()

    await repository.create_audit_log(
        audit_id="audit_other_tenant",
        connection_id="conn_2",
        user_id="user_2",
        tenant_id="tenant_2",
        application="outlook",
        operation="mail.send",
        service="graph",
        api_family="graph",
        risk_level="high",
        success=True,
        request_hash="hash_3",
    )

    logs = await repository.list_audit_logs(connection_id="conn_1", user_id="user_1", tenant_id="tenant_1")
    assert [log.audit_id for log in logs] == ["audit_newer", "audit_older"]
    assert logs[0].context["confirmation_id"] == "conf_1"

    marked_success = await repository.mark_audit_success("audit_older", response_status=200)
    assert marked_success is not None
    assert marked_success.status == "success"
    assert marked_success.response_status == 200

    marked_failure = await repository.mark_audit_failure(
        "audit_newer", response_status=429, error_code="RATE_LIMITED", error_message="Rate limited."
    )
    assert marked_failure is not None
    assert marked_failure.status == "failed"
    assert marked_failure.error_code == "RATE_LIMITED"

    operation_logs = await repository.list_audit_logs(operation="mail.send")
    assert [log.audit_id for log in operation_logs] == ["audit_other_tenant", "audit_newer"]


@pytest.mark.asyncio
async def test_repository_requires_injected_models() -> None:
    engine = create_engine("sqlite:///:memory:")
    session = sessionmaker(bind=engine)()

    with pytest.raises(ValueError, match="injected model classes"):
        MicrosoftConnectorRepository(session)
