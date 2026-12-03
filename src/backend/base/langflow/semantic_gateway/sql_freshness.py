"""Freshness enforcement for JAI Semantic Gateway Stage 3.

Evidence must originate from trusted application services.
Retrieving cached metadata does not constitute verification.
"""

from time import time

from pydantic import Field

from .sql_policy import PolicyModel, SQLPolicy


class FreshnessError(ValueError):
    """Raised when current policy validity cannot be established."""


class FreshnessConfig(PolicyModel):

    max_metadata_age_seconds: int = Field(
        default=300,
        ge=1,
        le=86400,
    )

    max_authorization_age_seconds: int = Field(
        default=60,
        ge=1,
        le=3600,
    )

    max_clock_skew_seconds: int = Field(
        default=5,
        ge=0,
        le=30,
    )


class FreshnessEvidence(PolicyModel):

    tenant_id: str = Field(min_length=1)

    user_id: str = Field(min_length=1)

    database_id: str = Field(min_length=1)

    metadata_version: str = Field(min_length=1)

    grant_id: str = Field(min_length=1)

    grant_version: str = Field(min_length=1)

    metadata_verified_at: int = Field(gt=0)

    authorization_verified_at: int = Field(gt=0)


def validate_timestamp(
    verified_at: int,
    now: int,
    max_age: int,
    max_clock_skew: int,
    prefix: str,
) -> None:

    if type(verified_at) is not int or verified_at <= 0:

        raise FreshnessError(
            f"{prefix}_TIMESTAMP_INVALID"
        )

    if verified_at > now + max_clock_skew:

        raise FreshnessError(
            f"{prefix}_TIMESTAMP_IN_FUTURE"
        )

    if now - verified_at >= max_age:

        raise FreshnessError(
            f"{prefix}_STALE"
        )


def validate_freshness(
    policy: SQLPolicy,
    evidence: FreshnessEvidence,
    config: FreshnessConfig,
) -> None:
    """Reject missing, inconsistent or expired evidence."""

    if not isinstance(policy, SQLPolicy):

        raise FreshnessError(
            "SQL_POLICY_REQUIRED"
        )

    if not policy.identity_bound:

        raise FreshnessError(
            "BOUND_POLICY_REQUIRED"
        )

    if not isinstance(evidence, FreshnessEvidence):

        raise FreshnessError(
            "FRESHNESS_EVIDENCE_REQUIRED"
        )

    if not isinstance(config, FreshnessConfig):

        raise FreshnessError(
            "FRESHNESS_CONFIG_REQUIRED"
        )

    # Revalidate models at the boundary.
    # Pydantic model_copy does not validate updates.

    try:

        policy = SQLPolicy.model_validate(
            policy.model_dump(mode="python", warnings="error")
        )

        evidence = FreshnessEvidence.model_validate(
            evidence.model_dump(mode="python", warnings="error")
        )

        config = FreshnessConfig.model_validate(
            config.model_dump(mode="python", warnings="error")
        )

    except Exception as exc:

        raise FreshnessError(
            "INVALID_FRESHNESS_INPUT"
        ) from exc

    checks = (

        (
            policy.tenant_id,
            evidence.tenant_id,
            "FRESHNESS_TENANT_MISMATCH",
        ),

        (
            policy.user_id,
            evidence.user_id,
            "FRESHNESS_USER_MISMATCH",
        ),

        (
            policy.database_id,
            evidence.database_id,
            "FRESHNESS_DATABASE_MISMATCH",
        ),

        (
            policy.metadata_version,
            evidence.metadata_version,
            "METADATA_VERSION_MISMATCH",
        ),

        (
            policy.grant_id,
            evidence.grant_id,
            "AUTHORIZATION_GRANT_MISMATCH",
        ),

        (
            policy.grant_version,
            evidence.grant_version,
            "AUTHORIZATION_VERSION_MISMATCH",
        ),

    )

    for expected, actual, error in checks:

        if expected != actual:

            raise FreshnessError(error)

    now = int(time())

    validate_timestamp(
        verified_at=evidence.metadata_verified_at,
        now=now,
        max_age=config.max_metadata_age_seconds,
        max_clock_skew=config.max_clock_skew_seconds,
        prefix="METADATA",
    )

    validate_timestamp(
        verified_at=evidence.authorization_verified_at,
        now=now,
        max_age=config.max_authorization_age_seconds,
        max_clock_skew=config.max_clock_skew_seconds,
        prefix="AUTHORIZATION",
    )


def freshness_remaining_seconds(
    policy: SQLPolicy,
    evidence: FreshnessEvidence,
    config: FreshnessConfig,
) -> int:
    """Calculate remaining validity using absolute deadlines."""

    validate_freshness(
        policy,
        evidence,
        config,
    )

    metadata_deadline = (
        evidence.metadata_verified_at
        + config.max_metadata_age_seconds
    )

    authorization_deadline = (
        evidence.authorization_verified_at
        + config.max_authorization_age_seconds
    )

    now = int(time())

    if (
        now >= metadata_deadline
        or now >= authorization_deadline
    ):
        raise FreshnessError(
            "FRESHNESS_WINDOW_EXPIRED"
        )

    deadline = min(
        metadata_deadline,
        authorization_deadline,
        now + policy.approval_ttl_seconds,
    )

    return deadline - now
