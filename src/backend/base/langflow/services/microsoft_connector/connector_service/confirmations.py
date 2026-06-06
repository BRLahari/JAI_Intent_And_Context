# ruff: noqa: TRY003, EM101, EM102
"""One-time confirmation lifecycle for protected Microsoft connector operations."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any, cast
from uuid import uuid4

from sqlalchemy import select

from langflow.services.database.models.microsoft_connector.model import MicrosoftConfirmation

from ._database import commit_refresh, execute, use_session
from .audit import sanitize_context

_DEFAULT_CONFIRMATION_TTL_SECONDS = 900
_VALID_STATUSES = {"pending", "approved", "consumed", "expired", "rejected"}


class ConfirmationError(ValueError):
    """Raised when a Microsoft connector confirmation cannot be used."""

    def __init__(self, message: str, *, code: str = "CONFIRMATION_REQUIRED") -> None:
        self.code = code
        super().__init__(message)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _ttl_seconds() -> int:
    raw_value = os.getenv("LANGFLOW_MICROSOFT_CONFIRMATION_TTL_SECONDS", str(_DEFAULT_CONFIRMATION_TTL_SECONDS))
    try:
        ttl = int(raw_value)
    except ValueError as exc:
        msg = "LANGFLOW_MICROSOFT_CONFIRMATION_TTL_SECONDS must be an integer."
        raise ConfirmationError(msg, code="INVALID_INPUT") from exc
    if ttl <= 0:
        msg = "LANGFLOW_MICROSOFT_CONFIRMATION_TTL_SECONDS must be greater than zero."
        raise ConfirmationError(msg, code="INVALID_INPUT")
    return ttl


def _is_expired(confirmation: MicrosoftConfirmation) -> bool:
    expires_at = confirmation.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return expires_at <= _now()


async def _get_locked(session: Any, confirmation_id: str) -> MicrosoftConfirmation | None:
    model = cast("Any", MicrosoftConfirmation)
    result = await execute(session, select(model).where(model.confirmation_id == confirmation_id).with_for_update())
    return result.scalars().first()


async def _expire_if_needed(session: Any, confirmation: MicrosoftConfirmation) -> MicrosoftConfirmation:
    if confirmation.status not in _VALID_STATUSES:
        msg = f"Unknown confirmation status {confirmation.status!r}."
        raise ConfirmationError(msg, code="INVALID_INPUT")
    if _is_expired(confirmation) and confirmation.status not in {"consumed", "expired", "rejected"}:
        confirmation.status = "expired"
        await commit_refresh(session, confirmation)
    return confirmation


async def create_confirmation(
    connection_id: str,
    operation: str,
    risk_level: str,
    payload_hash: str,
    preview: dict[str, Any] | None,
    context: dict[str, Any] | None,
    *,
    session: Any | None = None,
) -> MicrosoftConfirmation:
    """Create a pending confirmation bound to an operation and payload hash."""
    confirmation = MicrosoftConfirmation(
        confirmation_id=f"mconf_{uuid4().hex}",
        connection_id=connection_id,
        operation=operation,
        risk_level=risk_level,
        payload_hash=payload_hash,
        preview=sanitize_context(preview),
        context=sanitize_context(context),
        status="pending",
        expires_at=_now() + timedelta(seconds=_ttl_seconds()),
    )
    async with use_session(session) as db:
        await commit_refresh(db, confirmation)
    return confirmation


async def get_confirmation(confirmation_id: str, *, session: Any | None = None) -> MicrosoftConfirmation | None:
    """Get a confirmation, recording an explicit expired status when necessary."""
    async with use_session(session) as db:
        confirmation = await _get_locked(db, confirmation_id)
        if confirmation is None:
            return None
        return await _expire_if_needed(db, confirmation)


async def approve_confirmation(
    confirmation_id: str,
    current_user: Any | None = None,
    *,
    internal_caller: Any | None = None,
    session: Any | None = None,
) -> MicrosoftConfirmation:
    """Approve a pending confirmation on behalf of a user or trusted internal caller."""
    actor = current_user if current_user is not None else internal_caller
    if actor is None:
        msg = "A current user or internal caller is required to approve a confirmation."
        raise ConfirmationError(msg)
    async with use_session(session) as db:
        confirmation = await _get_locked(db, confirmation_id)
        if confirmation is None:
            raise ConfirmationError(f"Confirmation {confirmation_id!r} was not found.")
        await _expire_if_needed(db, confirmation)
        if confirmation.status == "expired":
            raise ConfirmationError(f"Confirmation {confirmation_id!r} has expired.", code="CONFIRMATION_EXPIRED")
        if confirmation.status == "consumed":
            raise ConfirmationError(
                f"Confirmation {confirmation_id!r} has already been consumed.", code="CONFIRMATION_CONSUMED"
            )
        if confirmation.status != "pending":
            raise ConfirmationError(
                f"Confirmation {confirmation_id!r} cannot be approved from {confirmation.status!r}."
            )
        confirmation.status = "approved"
        context = dict(confirmation.context)
        context["approved_by"] = _actor_identity(actor)
        confirmation.context = sanitize_context(context)
        await commit_refresh(db, confirmation)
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
    confirmation_id: str,
    operation: str,
    payload_hash: str,
    *,
    session: Any | None = None,
) -> MicrosoftConfirmation:
    """Validate that an approved, unexpired confirmation matches an invocation."""
    async with use_session(session) as db:
        confirmation = await _get_locked(db, confirmation_id)
        if confirmation is None:
            raise ConfirmationError(f"Confirmation {confirmation_id!r} was not found.")
        await _expire_if_needed(db, confirmation)
        if confirmation.status == "expired":
            raise ConfirmationError(f"Confirmation {confirmation_id!r} has expired.", code="CONFIRMATION_EXPIRED")
        if confirmation.status == "consumed":
            raise ConfirmationError(
                f"Confirmation {confirmation_id!r} has already been consumed.", code="CONFIRMATION_CONSUMED"
            )
        if confirmation.status != "approved":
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


async def consume_confirmation(confirmation_id: str, *, session: Any | None = None) -> MicrosoftConfirmation:
    """Atomically transition an approved confirmation to its one-time consumed state."""
    async with use_session(session) as db:
        confirmation = await _get_locked(db, confirmation_id)
        if confirmation is None:
            raise ConfirmationError(f"Confirmation {confirmation_id!r} was not found.")
        await _expire_if_needed(db, confirmation)
        if confirmation.status == "expired":
            raise ConfirmationError(f"Confirmation {confirmation_id!r} has expired.", code="CONFIRMATION_EXPIRED")
        if confirmation.status == "consumed":
            raise ConfirmationError(
                f"Confirmation {confirmation_id!r} has already been consumed.", code="CONFIRMATION_CONSUMED"
            )
        if confirmation.status != "approved":
            raise ConfirmationError(f"Confirmation {confirmation_id!r} is not approved.")
        confirmation.status = "consumed"
        confirmation.consumed_at = _now()
        await commit_refresh(db, confirmation)
        return confirmation
