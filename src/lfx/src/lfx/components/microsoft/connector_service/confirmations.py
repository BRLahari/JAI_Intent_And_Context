# ruff: noqa: TRY003, EM101, EM102
"""One-time confirmation lifecycle for protected Microsoft connector operations."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from lfx.components.microsoft._shared.confirmation import ConfirmationStatus
from lfx.components.microsoft.connector_service.audit import sanitize_context
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings

if TYPE_CHECKING:
    from lfx.components.microsoft.connector_service.repositories import MicrosoftConnectorRepository

_FINAL_STATUSES = {
    ConfirmationStatus.CONSUMED.value,
    ConfirmationStatus.EXPIRED.value,
    ConfirmationStatus.REJECTED.value,
}
_VALID_STATUSES = {status.value for status in ConfirmationStatus}


class ConfirmationError(ValueError):
    """Raised when a Microsoft connector confirmation cannot be used."""

    def __init__(self, message: str, *, code: str = "CONFIRMATION_REQUIRED") -> None:
        self.code = code
        super().__init__(message)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _is_expired(confirmation: Any) -> bool:
    expires_at = confirmation.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return expires_at <= _now()


async def _expire_if_needed(repository: MicrosoftConnectorRepository, confirmation: Any) -> Any:
    if confirmation.status not in _VALID_STATUSES:
        msg = f"Unknown confirmation status {confirmation.status!r}."
        raise ConfirmationError(msg, code="INVALID_INPUT")
    if _is_expired(confirmation) and confirmation.status not in _FINAL_STATUSES:
        confirmation.status = ConfirmationStatus.EXPIRED.value
        await repository.save_confirmation(confirmation)
    return confirmation


async def create_confirmation(
    repository: MicrosoftConnectorRepository,
    connection_id: str,
    operation: str,
    risk_level: str,
    payload_hash: str,
    preview: dict[str, Any] | None,
    context: dict[str, Any] | None,
    *,
    settings: MicrosoftConnectorSettings | None = None,
) -> Any:
    """Create a pending confirmation bound to an operation and payload hash."""
    connector_settings = settings or MicrosoftConnectorSettings()
    return await repository.create_confirmation(
        connection_id=connection_id,
        operation=operation,
        risk_level=risk_level.value if hasattr(risk_level, "value") else str(risk_level),
        payload_hash=payload_hash,
        preview=sanitize_context(preview),
        context=sanitize_context(context),
        status=ConfirmationStatus.PENDING,
        expires_at=_now() + timedelta(seconds=connector_settings.confirmation_ttl_seconds),
    )


async def get_confirmation(repository: MicrosoftConnectorRepository, confirmation_id: str) -> Any | None:
    """Get a confirmation, recording an explicit expired status when necessary."""
    confirmation = await repository.get_confirmation(confirmation_id)
    if confirmation is None:
        return None
    return await _expire_if_needed(repository, confirmation)


async def approve_confirmation(
    repository: MicrosoftConnectorRepository,
    confirmation_id: str,
    current_user: Any | None = None,
    *,
    internal_caller: Any | None = None,
) -> Any:
    """Approve a pending confirmation on behalf of a user or trusted internal caller."""
    actor = current_user if current_user is not None else internal_caller
    if actor is None:
        msg = "A current user or internal caller is required to approve a confirmation."
        raise ConfirmationError(msg)
    confirmation = await repository.get_confirmation(confirmation_id)
    if confirmation is None:
        raise ConfirmationError(f"Confirmation {confirmation_id!r} was not found.")
    await _expire_if_needed(repository, confirmation)
    if confirmation.status == ConfirmationStatus.EXPIRED.value:
        raise ConfirmationError(f"Confirmation {confirmation_id!r} has expired.", code="CONFIRMATION_EXPIRED")
    if confirmation.status == ConfirmationStatus.CONSUMED.value:
        raise ConfirmationError(
            f"Confirmation {confirmation_id!r} has already been consumed.", code="CONFIRMATION_CONSUMED"
        )
    if confirmation.status != ConfirmationStatus.PENDING.value:
        raise ConfirmationError(f"Confirmation {confirmation_id!r} cannot be approved from {confirmation.status!r}.")
    confirmation.status = ConfirmationStatus.APPROVED.value
    if hasattr(confirmation, "approved_at"):
        confirmation.approved_at = _now()
    context = dict(confirmation.context or {})
    context["approved_by"] = _actor_identity(actor)
    confirmation.context = sanitize_context(context)
    await repository.save_confirmation(confirmation)
    return confirmation


def _actor_identity(actor: Any) -> str:
    if isinstance(actor, str):
        return actor
    if isinstance(actor, dict):
        for key in ("id", "user_id", "username", "name"):
            if actor.get(key) is not None:
                return str(actor[key])
        return "internal"
    for key in ("id", "user_id", "username", "name"):
        value = getattr(actor, key, None)
        if value is not None:
            return str(value)
    return type(actor).__name__


async def validate_confirmation_for_invoke(
    repository: MicrosoftConnectorRepository,
    confirmation_id: str,
    operation: str,
    payload_hash: str,
) -> Any:
    """Validate that an approved, unexpired confirmation matches an invocation."""
    confirmation = await repository.get_confirmation(confirmation_id)
    if confirmation is None:
        raise ConfirmationError(f"Confirmation {confirmation_id!r} was not found.")
    await _expire_if_needed(repository, confirmation)
    if confirmation.status == ConfirmationStatus.EXPIRED.value:
        raise ConfirmationError(f"Confirmation {confirmation_id!r} has expired.", code="CONFIRMATION_EXPIRED")
    if confirmation.status == ConfirmationStatus.CONSUMED.value:
        raise ConfirmationError(
            f"Confirmation {confirmation_id!r} has already been consumed.", code="CONFIRMATION_CONSUMED"
        )
    if confirmation.status != ConfirmationStatus.APPROVED.value:
        raise ConfirmationError(f"Confirmation {confirmation_id!r} is not approved.")
    if confirmation.operation != operation:
        raise ConfirmationError(
            "Confirmation operation does not match the invocation operation.", code="OPERATION_MISMATCH"
        )
    if confirmation.payload_hash != payload_hash:
        raise ConfirmationError(
            "Confirmation payload hash does not match the invocation payload hash.", code="PAYLOAD_HASH_MISMATCH"
        )
    return confirmation


async def consume_confirmation(repository: MicrosoftConnectorRepository, confirmation_id: str) -> Any:
    """Atomically transition an approved confirmation to its one-time consumed state."""
    confirmation = await repository.get_confirmation(confirmation_id)
    if confirmation is None:
        raise ConfirmationError(f"Confirmation {confirmation_id!r} was not found.")
    await _expire_if_needed(repository, confirmation)
    if confirmation.status == ConfirmationStatus.EXPIRED.value:
        raise ConfirmationError(f"Confirmation {confirmation_id!r} has expired.", code="CONFIRMATION_EXPIRED")
    if confirmation.status == ConfirmationStatus.CONSUMED.value:
        raise ConfirmationError(
            f"Confirmation {confirmation_id!r} has already been consumed.", code="CONFIRMATION_CONSUMED"
        )
    if confirmation.status != ConfirmationStatus.APPROVED.value:
        raise ConfirmationError(f"Confirmation {confirmation_id!r} is not approved.")
    confirmation.status = ConfirmationStatus.CONSUMED.value
    if hasattr(confirmation, "consumed_at"):
        confirmation.consumed_at = _now()
    await repository.save_confirmation(confirmation)
    return confirmation


__all__ = [
    "ConfirmationError",
    "approve_confirmation",
    "consume_confirmation",
    "create_confirmation",
    "get_confirmation",
    "validate_confirmation_for_invoke",
]
