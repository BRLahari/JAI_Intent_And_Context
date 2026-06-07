from datetime import datetime, timedelta, timezone

import pytest
from langflow.api.v1.microsoft_dependencies import microsoft_repository
from langflow.services.database.models.microsoft_connector.model import MicrosoftConfirmation
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError
from lfx.components.microsoft._shared.risk import RiskLevel
from lfx.components.microsoft.connector_service.confirmations import (
    ConfirmationError,
    approve_confirmation,
    consume_confirmation,
    create_confirmation,
    validate_confirmation_for_invoke,
)
from lfx.components.microsoft.connector_service.policy import validate_confirmation_policy_for_invoke
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlmodel import SQLModel


@pytest.fixture
async def session():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as connection:
        await connection.run_sync(
            lambda sync_connection: SQLModel.metadata.create_all(
                sync_connection,
                tables=[MicrosoftConfirmation.__table__],
            )
        )
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        yield db
    await engine.dispose()


async def _approved_confirmation(session, *, payload_hash: str = "payload-hash") -> MicrosoftConfirmation:
    confirmation = await create_confirmation(
        microsoft_repository(session),
        "connection-id",
        "mail.send",
        RiskLevel.WRITE_HIGH.value,
        payload_hash,
        {},
        {}
    )
    return await approve_confirmation(
        microsoft_repository(session), confirmation.confirmation_id, internal_caller="test"
    )


@pytest.mark.asyncio
async def test_create_confirmation_returns_confirmation_id(session) -> None:
    confirmation = await create_confirmation(
        microsoft_repository(session),
        "connection-id",
        "mail.send",
        RiskLevel.WRITE_HIGH.value,
        "payload-hash",
        {},
        {}
    )

    assert confirmation.confirmation_id.startswith("mconf_")


@pytest.mark.asyncio
async def test_expired_confirmation_is_rejected(session) -> None:
    confirmation = await _approved_confirmation(session)
    confirmation.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await session.commit()

    with pytest.raises(ConfirmationError) as exc_info:
        await validate_confirmation_for_invoke(microsoft_repository(session),
            confirmation.confirmation_id,
            "mail.send",
            "payload-hash"
        )

    assert exc_info.value.code == "CONFIRMATION_EXPIRED"


@pytest.mark.asyncio
async def test_consumed_confirmation_is_rejected_on_second_use(session) -> None:
    confirmation = await _approved_confirmation(session)

    await consume_confirmation(microsoft_repository(session), confirmation.confirmation_id)
    with pytest.raises(ConfirmationError) as exc_info:
        await consume_confirmation(microsoft_repository(session), confirmation.confirmation_id)

    assert exc_info.value.code == "CONFIRMATION_CONSUMED"


@pytest.mark.asyncio
async def test_payload_hash_mismatch_is_rejected(session) -> None:
    confirmation = await _approved_confirmation(session)

    with pytest.raises(ConfirmationError) as exc_info:
        await validate_confirmation_for_invoke(microsoft_repository(session),
            confirmation.confirmation_id,
            "mail.send",
            "different-payload-hash"
        )

    assert exc_info.value.code == "PAYLOAD_HASH_MISMATCH"


@pytest.mark.asyncio
async def test_write_high_operation_without_confirmation_returns_confirmation_required(session) -> None:
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        await validate_confirmation_policy_for_invoke(microsoft_repository(session),
            RiskLevel.WRITE_HIGH,
            "mail.send",
            "payload-hash",
            None,
            allowed_by_policy=False
        )

    assert exc_info.value.code == "CONFIRMATION_REQUIRED"
