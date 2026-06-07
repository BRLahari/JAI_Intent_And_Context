from uuid import uuid4

import pytest
from langflow.api.v1.microsoft_dependencies import microsoft_repository
from langflow.services.database.models.microsoft_connector.model import MicrosoftAuditLog
from lfx.components.microsoft.connector_service.audit import (
    create_audit_event,
    list_audit_events,
    mark_audit_failure,
    mark_audit_success,
)
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlmodel import SQLModel


@pytest.fixture
async def session():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as connection:
        await connection.run_sync(
            lambda sync_connection: SQLModel.metadata.create_all(
                sync_connection,
                tables=[MicrosoftAuditLog.__table__],
            )
        )
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        yield db
    await engine.dispose()


async def _create_event(session, **overrides) -> MicrosoftAuditLog:
    values = {
        "request_hash": "request-hash",
        "operation": "mail.send",
        "application": "outlook",
        "connection_id": "connection-id",
        "status": "pending",
        "risk_level": "write_high",
        "service": "graph",
        "api_family": "mail",
        "user_id": uuid4(),
        "tenant_id": "tenant-id",
    }
    values.update(overrides)
    return await create_audit_event(microsoft_repository(session), **values)


@pytest.mark.asyncio
async def test_audit_log_is_created_on_success(session) -> None:
    event = await _create_event(session)

    successful = await mark_audit_success(microsoft_repository(session), event.audit_id, 200)

    assert successful.status == "success"
    assert successful.response_status == 200


@pytest.mark.asyncio
async def test_audit_log_is_created_on_failure(session) -> None:
    event = await _create_event(session)

    failed = await mark_audit_failure(
        microsoft_repository(session),
        event.audit_id,
        500,
        error_code="INVOKE_FAILED",
        error_message="Microsoft request failed",
    )

    assert failed.status == "failed"
    assert failed.response_status == 500
    assert failed.error_code == "INVOKE_FAILED"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("filter_name", "filter_value"),
    [
        ("connection_id", "matching-connection"),
        ("operation", "calendar.create"),
        ("application", "calendar"),
        ("status", "success"),
    ],
)
async def test_audit_query_filters(session, filter_name: str, filter_value: str) -> None:
    matching = await _create_event(session, **{filter_name: filter_value})
    await _create_event(session)

    events = await list_audit_events(microsoft_repository(session), **{filter_name: filter_value})

    assert [event.audit_id for event in events] == [matching.audit_id]


@pytest.mark.asyncio
async def test_audit_query_returns_confirmation_required_and_success_events(session) -> None:
    confirmation = await _create_event(
        session,
        operation="calendar.create_event",
        status="confirmation_required",
        context={
            "confirmation_id": "mconf_audit_1",
            "access_token": "audit-access-token",
            "refresh_token": "audit-refresh-token",
            "connector_api_key": "audit-api-key",
            "client_secret": "audit-client-secret",
            "note": "Bearer audit-bearer-token",
        },
    )
    success = await _create_event(session, operation="calendar.create_event", status="success")

    events = await list_audit_events(microsoft_repository(session), operation="calendar.create_event")
    confirmation_events = await list_audit_events(
        microsoft_repository(session), operation="calendar.create_event", status="confirmation_required"
    )
    success_events = await list_audit_events(
        microsoft_repository(session), operation="calendar.create_event", status="success"
    )

    assert {event.audit_id for event in events} == {confirmation.audit_id, success.audit_id}
    assert [event.audit_id for event in confirmation_events] == [confirmation.audit_id]
    assert [event.audit_id for event in success_events] == [success.audit_id]
    assert confirmation_events[0].context == {
        "confirmation_id": "mconf_audit_1",
        "note": "Bearer [REDACTED]",
    }
