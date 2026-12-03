"""Authenticated SQL approval binding for JAI Stage 3."""

import hashlib
import hmac
import json
import secrets

from time import time

from pydantic import BaseModel, ConfigDict, Field

from .contracts import (
    GatewayRequest,
    CompiledQuery,
    ValidationOutcome,
)

from .sql_policy import SQLPolicy
from .sql_validator import validate_sql


# Process-local signing key.
# Never expose this through logs or API responses.
_APPROVAL_KEY = secrets.token_bytes(32)


class SQLApproval(BaseModel):

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        strict=True,
    )

    trace_id: str
    tenant_id: str
    user_id: str
    policy_id: str

    policy_fingerprint: str
    query_fingerprint: str
    request_fingerprint: str

    issued_at: int = Field(ge=0)
    expires_at: int = Field(ge=0)

    approval_id: str
    signature: str


def canonicalize(value):

    if isinstance(value, dict):
        return {
            key: canonicalize(item)
            for key, item in value.items()
        }

    if isinstance(value, (set, frozenset)):
        return sorted(
            canonicalize(item)
            for item in value
        )

    if isinstance(value, (list, tuple)):
        return [
            canonicalize(item)
            for item in value
        ]

    return value


def canonical_bytes(value) -> bytes:

    payload = json.dumps(
        canonicalize(value),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )

    return payload.encode("utf-8")


def fingerprint(value) -> str:

    return hashlib.sha256(
        canonical_bytes(value)
    ).hexdigest()


def policy_fingerprint(policy: SQLPolicy) -> str:

    return fingerprint(
        policy.model_dump(mode="python")
    )


def query_fingerprint(query: CompiledQuery) -> str:

    return fingerprint(
        query.model_dump(mode="python")
    )


def request_fingerprint(request: GatewayRequest) -> str:

    return fingerprint(
        request.model_dump(mode="python")
    )


def _sign(payload: dict) -> str:

    return hmac.new(
        _APPROVAL_KEY,
        canonical_bytes(payload),
        hashlib.sha256,
    ).hexdigest()


def reject(error):

    return ValidationOutcome(
        passed=False,
        errors=(error,),
    ), None


def approve_sql(
    request: GatewayRequest,
    query: CompiledQuery,
    policy: SQLPolicy,
    *,
    expires_no_later_than: int | None = None,
) -> tuple[ValidationOutcome, SQLApproval | None]:

    try:

        if request.trace_id != query.trace_id:
            return reject("TRACE_ID_MISMATCH")

        if request.tenant_id != policy.tenant_id:
            return reject("TENANT_ID_MISMATCH")

        if policy.user_id is not None:
            if request.user_id != policy.user_id:
                return reject("POLICY_USER_MISMATCH")

        if policy.scope_mode == "database_enforced":
            return reject(
                "DATABASE_SCOPE_VERIFICATION_REQUIRED"
            )

        outcome = validate_sql(
            query,
            policy,
        )

        if not outcome.passed:
            return outcome, None

        issued_at = int(time())

        expires_at = (
            issued_at + policy.approval_ttl_seconds
        )

        if expires_no_later_than is not None:

            if type(expires_no_later_than) is not int:
                return reject(
                    "INVALID_APPROVAL_DEADLINE"
                )

            expires_at = min(
                expires_at,
                expires_no_later_than,
            )

        if expires_at <= issued_at:
            return reject(
                "APPROVAL_DEADLINE_EXPIRED"
            )

        payload = {
            "trace_id": request.trace_id,
            "tenant_id": request.tenant_id,
            "user_id": request.user_id,
            "policy_id": policy.policy_id,

            "policy_fingerprint":
                policy_fingerprint(policy),

            "query_fingerprint":
                query_fingerprint(query),

            "request_fingerprint":
                request_fingerprint(request),

            "issued_at": issued_at,

            "expires_at": expires_at,

            "approval_id":
                secrets.token_hex(16),
        }

        approval = SQLApproval(
            **payload,
            signature=_sign(payload),
        )

        return outcome, approval

    except Exception:
        return reject("APPROVAL_CREATION_FAILED")


def verify_approval(
    approval: SQLApproval,
    request: GatewayRequest,
    query: CompiledQuery,
    policy: SQLPolicy,
) -> bool:

    try:

        if not isinstance(approval, SQLApproval):
            return False

        if policy.user_id is not None:
            if request.user_id != policy.user_id:
                return False

        if policy.scope_mode == "database_enforced":
            return False

        payload = approval.model_dump(
            mode="python",
            exclude={"signature"},
        )

        # Authenticate approval before trusting its fields.
        if not hmac.compare_digest(
            approval.signature,
            _sign(payload),
        ):
            return False

        now = int(time())

        if not (
            approval.issued_at
            <= now
            < approval.expires_at
        ):
            return False

        if not (
            0
            < approval.expires_at - approval.issued_at
            <= policy.approval_ttl_seconds
        ):
            return False

        if (
            approval.trace_id != request.trace_id
            or approval.trace_id != query.trace_id
            or approval.tenant_id != request.tenant_id
            or approval.tenant_id != policy.tenant_id
            or approval.user_id != request.user_id
            or approval.policy_id != policy.policy_id
        ):
            return False

        if not hmac.compare_digest(
            approval.policy_fingerprint,
            policy_fingerprint(policy),
        ):
            return False

        if not hmac.compare_digest(
            approval.query_fingerprint,
            query_fingerprint(query),
        ):
            return False

        if not hmac.compare_digest(
            approval.request_fingerprint,
            request_fingerprint(request),
        ):
            return False

        return True

    except Exception:
        return False
