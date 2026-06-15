from datetime import datetime, timedelta, timezone

import pytest
from langflow.api.v1.microsoft_dependencies import microsoft_repository
from langflow.services.database.models.microsoft_connector.model import MicrosoftConfirmation
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError
from lfx.components.microsoft._shared.risk import RiskLevel
from lfx.components.microsoft.connector_service.confirmations import (
    approve_confirmation,
    create_confirmation,
    get_confirmation,
)
from lfx.components.microsoft.connector_service.policy import (
    consume_confirmation_after_invoke,
    validate_confirmation_policy_for_invoke,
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
                tables=[MicrosoftConfirmation.__table__],
            )
        )
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        yield db
    await engine.dispose()


async def _approved_confirmation(session, risk_level: RiskLevel = RiskLevel.WRITE_HIGH) -> MicrosoftConfirmation:
    confirmation = await create_confirmation(
        microsoft_repository(session), "conn", "mail.send", risk_level.value, "payload-hash", {}, {}
    )
    await approve_confirmation(microsoft_repository(session), confirmation.confirmation_id, internal_caller="worker")
    return confirmation


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("risk_level", "audit_required"),
    [(RiskLevel.READ, False), (RiskLevel.WRITE_LOW, True)],
)
async def test_unprotected_risk_levels_do_not_require_confirmation(session, risk_level, audit_required) -> None:
    decision = await validate_confirmation_policy_for_invoke(
        microsoft_repository(session), risk_level, "mail.send", "payload-hash", None, allowed_by_policy=False
    )

    assert decision.audit_required is audit_required
    assert decision.confirmation_id_to_consume is None
    await consume_confirmation_after_invoke(microsoft_repository(session), decision)


@pytest.mark.asyncio
async def test_write_high_requires_confirmation_with_explicit_code(session) -> None:
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        await validate_confirmation_policy_for_invoke(
            microsoft_repository(session),
            RiskLevel.WRITE_HIGH,
            "mail.send",
            "payload-hash",
            None,
            allowed_by_policy=False,
        )

    assert exc_info.value.code == "CONFIRMATION_REQUIRED"


@pytest.mark.asyncio
async def test_write_high_confirmation_is_consumed_only_after_success(session) -> None:
    confirmation = await _approved_confirmation(session)

    decision = await validate_confirmation_policy_for_invoke(
        microsoft_repository(session),
        RiskLevel.WRITE_HIGH,
        "mail.send",
        "payload-hash",
        confirmation.confirmation_id,
        allowed_by_policy=False,
    )

    loaded = await get_confirmation(microsoft_repository(session), confirmation.confirmation_id)
    assert loaded is not None
    assert loaded.status == "approved"

    await consume_confirmation_after_invoke(microsoft_repository(session), decision)
    consumed = await get_confirmation(microsoft_repository(session), confirmation.confirmation_id)
    assert consumed is not None
    assert consumed.status == "consumed"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("operation", "payload_hash", "expected_code"),
    [
        ("mail.delete", "payload-hash", "OPERATION_MISMATCH"),
        ("mail.send", "other-hash", "PAYLOAD_HASH_MISMATCH"),
    ],
)
async def test_write_high_rejects_confirmation_binding_mismatch(
    session, operation, payload_hash, expected_code
) -> None:
    confirmation = await _approved_confirmation(session)

    with pytest.raises(MicrosoftConnectorError) as exc_info:
        await validate_confirmation_policy_for_invoke(
            microsoft_repository(session),
            RiskLevel.WRITE_HIGH,
            operation,
            payload_hash,
            confirmation.confirmation_id,
            allowed_by_policy=False,
        )

    assert exc_info.value.code == expected_code


@pytest.mark.asyncio
async def test_write_high_rejects_expired_and_consumed_confirmations(session) -> None:
    expired = await _approved_confirmation(session)
    expired.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await session.commit()

    with pytest.raises(MicrosoftConnectorError) as expired_error:
        await validate_confirmation_policy_for_invoke(
            microsoft_repository(session),
            RiskLevel.WRITE_HIGH,
            "mail.send",
            "payload-hash",
            expired.confirmation_id,
            allowed_by_policy=False,
        )
    assert expired_error.value.code == "CONFIRMATION_EXPIRED"

    consumed = await _approved_confirmation(session)
    decision = await validate_confirmation_policy_for_invoke(
        microsoft_repository(session),
        RiskLevel.WRITE_HIGH,
        "mail.send",
        "payload-hash",
        consumed.confirmation_id,
        allowed_by_policy=False,
    )
    await consume_confirmation_after_invoke(microsoft_repository(session), decision)

    with pytest.raises(MicrosoftConnectorError) as consumed_error:
        await validate_confirmation_policy_for_invoke(
            microsoft_repository(session),
            RiskLevel.WRITE_HIGH,
            "mail.send",
            "payload-hash",
            consumed.confirmation_id,
            allowed_by_policy=False,
        )
    assert consumed_error.value.code == "CONFIRMATION_CONSUMED"


@pytest.mark.asyncio
async def test_destructive_operation_requires_explicit_policy_allow_and_confirmation(session) -> None:
    confirmation = await _approved_confirmation(session, RiskLevel.DESTRUCTIVE)

    with pytest.raises(MicrosoftConnectorError) as blocked_error:
        await validate_confirmation_policy_for_invoke(
            microsoft_repository(session),
            RiskLevel.DESTRUCTIVE,
            "mail.send",
            "payload-hash",
            confirmation.confirmation_id,
            allowed_by_policy=False,
        )
    assert blocked_error.value.code == "DESTRUCTIVE_OPERATION_BLOCKED"

    decision = await validate_confirmation_policy_for_invoke(
        microsoft_repository(session),
        RiskLevel.DESTRUCTIVE,
        "mail.send",
        "payload-hash",
        confirmation.confirmation_id,
        allowed_by_policy=True,
    )
    await consume_confirmation_after_invoke(microsoft_repository(session), decision)

    consumed = await get_confirmation(microsoft_repository(session), confirmation.confirmation_id)
    assert consumed is not None
    assert consumed.status == "consumed"


@pytest.mark.asyncio
async def test_confirmation_must_match_invocation_risk_level(session) -> None:
    confirmation = await _approved_confirmation(session, RiskLevel.DESTRUCTIVE)

    with pytest.raises(MicrosoftConnectorError) as exc_info:
        await validate_confirmation_policy_for_invoke(
            microsoft_repository(session),
            RiskLevel.WRITE_HIGH,
            "mail.send",
            "payload-hash",
            confirmation.confirmation_id,
            allowed_by_policy=False,
        )

    assert exc_info.value.code == "CONFIRMATION_REQUIRED"
