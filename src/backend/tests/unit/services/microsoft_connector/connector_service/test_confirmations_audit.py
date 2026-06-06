from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from langflow.services.database.models.microsoft_connector.model import MicrosoftAuditLog, MicrosoftConfirmation
from langflow.services.microsoft_connector.connector_service.audit import (
    create_audit_event,
    list_audit_events,
    mark_audit_failure,
    mark_audit_success,
)
from langflow.services.microsoft_connector.connector_service.confirmations import (
    ConfirmationError,
    approve_confirmation,
    consume_confirmation,
    create_confirmation,
    get_confirmation,
    validate_confirmation_for_invoke,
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
                tables=[MicrosoftConfirmation.__table__, MicrosoftAuditLog.__table__],
            )
        )
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        yield db
    await engine.dispose()


@pytest.mark.asyncio
async def test_confirmation_lifecycle_is_bound_and_one_time(session, monkeypatch) -> None:
    monkeypatch.setenv("LANGFLOW_MICROSOFT_CONFIRMATION_TTL_SECONDS", "60")
    confirmation = await create_confirmation("conn", "mail.send", "high", "hash", {}, {}, session=session)

    assert confirmation.confirmation_id.startswith("mconf_")
    assert confirmation.status == "pending"
    await approve_confirmation(confirmation.confirmation_id, current_user={"id": "user-1"}, session=session)
    await validate_confirmation_for_invoke(confirmation.confirmation_id, "mail.send", "hash", session=session)

    with pytest.raises(ConfirmationError, match="operation"):
        await validate_confirmation_for_invoke(confirmation.confirmation_id, "mail.delete", "hash", session=session)
    with pytest.raises(ConfirmationError, match="payload hash"):
        await validate_confirmation_for_invoke(confirmation.confirmation_id, "mail.send", "other", session=session)

    consumed = await consume_confirmation(confirmation.confirmation_id, session=session)
    assert consumed.status == "consumed"
    with pytest.raises(ConfirmationError, match="already been consumed"):
        await consume_confirmation(confirmation.confirmation_id, session=session)


@pytest.mark.asyncio
async def test_expired_confirmation_is_rejected_and_marked_expired(session) -> None:
    confirmation = await create_confirmation("conn", "mail.send", "high", "hash", {}, {}, session=session)
    confirmation.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await session.commit()

    loaded = await get_confirmation(confirmation.confirmation_id, session=session)
    assert loaded is not None
    assert loaded.status == "expired"
    with pytest.raises(ConfirmationError, match="expired"):
        await approve_confirmation(confirmation.confirmation_id, internal_caller="worker", session=session)


@pytest.mark.asyncio
async def test_audit_events_are_sanitized_filterable_and_pageable(session) -> None:
    common = {
        "request_hash": "hash",
        "operation": "mail.send",
        "application": "outlook",
        "connection_id": "conn",
        "status": "pending",
        "risk_level": "high",
        "service": "graph",
        "api_family": "mail",
        "user_id": uuid4(),
        "tenant_id": "tenant",
        "session": session,
    }
    first = await create_audit_event(
        **common,
        context={"request_id": "keep", "access_token": "remove", "nested": {"password": "remove"}},
    )
    second = await create_audit_event(**common)
    await mark_audit_success(first.audit_id, 202, context={"authorization": "remove"}, session=session)
    await mark_audit_failure(
        second.audit_id,
        500,
        error_code="failure",
        error_message="authorization=Bearer super-secret",
        context={"cookie": "remove"},
        session=session,
    )

    successes = await list_audit_events(connection_id="conn", status="success", session=session)
    assert [event.audit_id for event in successes] == [first.audit_id]
    assert successes[0].context == {"request_id": "keep", "nested": {}}

    page = await list_audit_events(limit=1, session=session)
    next_page = await list_audit_events(limit=1, cursor=page[0].audit_id, session=session)
    assert len(next_page) == 1
    assert next_page[0].audit_id != page[0].audit_id
    assert "super-secret" not in (next_page[0].error_message or "")
