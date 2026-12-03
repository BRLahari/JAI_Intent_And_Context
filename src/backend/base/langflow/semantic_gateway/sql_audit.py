"""Structured audit logging for JAI SQL validation."""

import json
import logging
from time import perf_counter

from .contracts import (
    GatewayRequest,
    CompiledQuery,
    ValidationOutcome,
)
from .sql_policy import SQLPolicy
from .sql_approval import (
    SQLApproval,
    approve_sql,
)


logger = logging.getLogger(
    "jai.semantic_gateway.sql_validation"
)


def emit_audit_event(
    request: GatewayRequest,
    policy: SQLPolicy | None,
    outcome: ValidationOutcome,
    duration_ms: float,
    approval: SQLApproval | None,
) -> None:

    event = {
        "event": "semantic_gateway.sql_validation",
        "stage": 3,
        "validator": "sqlglot",
        "trace_id": request.trace_id,
        "tenant_id": request.tenant_id,
        "policy_id": policy.policy_id if policy else None,
        "database_id": policy.database_id if policy else None,
        "grant_version": policy.grant_version if policy else None,
        "metadata_version": policy.metadata_version if policy else None,
        "identity_bound": policy.identity_bound if policy else None,
        "status": (
            "approved"
            if outcome.passed
            else "rejected"
        ),
        "error_codes": [
            error.split(":", 1)[0]
            for error in outcome.errors
        ],
        "duration_ms": round(duration_ms, 3),
        "approval_issued": approval is not None,
    }

    level = (
        logging.INFO
        if outcome.passed
        else logging.WARNING
    )

    logger.log(
        level,
        json.dumps(
            event,
            ensure_ascii=True,
            separators=(",", ":"),
        ),
    )


def validate_and_approve(
    request: GatewayRequest,
    query: CompiledQuery,
    policy: SQLPolicy,
) -> tuple[ValidationOutcome, SQLApproval | None]:
    """Public Stage 3 entry point with audit logging."""

    started = perf_counter()

    try:
        outcome, approval = approve_sql(
            request,
            query,
            policy,
        )

    except Exception:
        outcome = ValidationOutcome(
            passed=False,
            errors=("INTERNAL_APPROVAL_ERROR",),
        )
        approval = None

    duration_ms = (
        perf_counter() - started
    ) * 1000

    try:
        emit_audit_event(
            request,
            policy,
            outcome,
            duration_ms,
            approval,
        )

    except Exception:
        return ValidationOutcome(
            passed=False,
            errors=("AUDIT_LOGGING_FAILED",),
        ), None

    return outcome, approval
