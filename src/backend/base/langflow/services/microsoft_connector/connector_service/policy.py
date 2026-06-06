"""Central invocation policy for Microsoft connector operations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft._shared.risk import RiskLevel

from .confirmations import ConfirmationError, consume_confirmation, validate_confirmation_for_invoke


@dataclass(frozen=True, slots=True)
class ConfirmationPolicyDecision:
    """Policy obligations that an invocation caller must fulfill."""

    risk_level: RiskLevel
    audit_required: bool
    confirmation_id_to_consume: str | None = None


async def validate_confirmation_policy_for_invoke(
    risk_level: RiskLevel | str,
    operation: str,
    payload_hash: str,
    confirmation_id: str | None,
    *,
    allowed_by_policy: bool,
    session: Any | None = None,
) -> ConfirmationPolicyDecision:
    """Validate the risk policy before invoking a Microsoft operation.

    Callers must create success/failure audit events when ``audit_required`` is
    true. After a successful protected invocation, pass the returned decision
    to :func:`consume_confirmation_after_invoke` so the confirmation remains
    reusable when the invocation itself fails.
    """
    normalized_risk_level = _normalize_risk_level(risk_level)
    if normalized_risk_level == RiskLevel.READ:
        return ConfirmationPolicyDecision(risk_level=normalized_risk_level, audit_required=False)
    if normalized_risk_level == RiskLevel.WRITE_LOW:
        return ConfirmationPolicyDecision(risk_level=normalized_risk_level, audit_required=True)
    if normalized_risk_level == RiskLevel.DESTRUCTIVE and allowed_by_policy is not True:
        raise MicrosoftConnectorError(
            code="DESTRUCTIVE_OPERATION_BLOCKED",
            message="The destructive operation is blocked by policy.",
        )
    if not confirmation_id:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.CONFIRMATION_REQUIRED,
            message="A valid confirmation is required.",
        )

    try:
        confirmation = await validate_confirmation_for_invoke(
            confirmation_id,
            operation,
            payload_hash,
            session=session,
        )
    except ConfirmationError as exc:
        raise MicrosoftConnectorError(code=exc.code, message=str(exc)) from exc

    if confirmation.risk_level != normalized_risk_level.value:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.CONFIRMATION_REQUIRED,
            message="The confirmation risk level does not match the invocation risk level.",
        )
    return ConfirmationPolicyDecision(
        risk_level=normalized_risk_level,
        audit_required=False,
        confirmation_id_to_consume=confirmation_id,
    )


async def consume_confirmation_after_invoke(
    decision: ConfirmationPolicyDecision,
    *,
    session: Any | None = None,
) -> None:
    """Consume a protected invocation's confirmation after the invoke succeeds."""
    if decision.confirmation_id_to_consume is None:
        return
    try:
        await consume_confirmation(decision.confirmation_id_to_consume, session=session)
    except ConfirmationError as exc:
        raise MicrosoftConnectorError(code=exc.code, message=str(exc)) from exc


def _normalize_risk_level(risk_level: RiskLevel | str) -> RiskLevel:
    try:
        return RiskLevel(risk_level)
    except ValueError as exc:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.INVALID_INPUT,
            message=f"Unknown Microsoft connector risk level: {risk_level!r}.",
        ) from exc
