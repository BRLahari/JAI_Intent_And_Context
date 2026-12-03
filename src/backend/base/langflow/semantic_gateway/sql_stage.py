"""Unified Stage 3 SQL validation interface for JAI."""

import logging

from dataclasses import dataclass
from time import monotonic
from typing import Protocol

from .contracts import (
    GatewayRequest,
    CompiledQuery,
    ValidationOutcome,
)

from .sql_policy import SQLPolicy

from .sql_policy_builder import (
    ValidatedMetadata,
    AuthorizationGrant,
    PolicyBuildError,
    build_sql_policy,
)

from .sql_config import SQLValidationSettings

from .sql_freshness import (
    FreshnessEvidence,
    FreshnessError,
    freshness_remaining_seconds,
)

from .sql_approval import (
    SQLApproval,
    approve_sql,
)

from .sql_audit import emit_audit_event


logger = logging.getLogger(
    "jai.semantic_gateway.stage3"
)


@dataclass(frozen=True)
class TrustedSQLContext:
    """Context supplied by trusted gateway services.

    Must not originate from an LLM or user prompt.
    """

    tenant_id: str
    user_id: str
    database_id: str
    metadata: ValidatedMetadata
    authorization: AuthorizationGrant
    freshness: FreshnessEvidence


class SQLContextProvider(Protocol):

    def load_context(
        self,
        request: GatewayRequest,
        database_id: str,
    ) -> TrustedSQLContext:
        ...


@dataclass(frozen=True)
class Stage3Result:

    trace_id: str
    outcome: ValidationOutcome
    approved_query: CompiledQuery | None = None
    approval: SQLApproval | None = None
    policy: SQLPolicy | None = None

    @property
    def passed(self) -> bool:

        return (
            self.outcome.passed
            and self.approved_query is not None
            and self.approval is not None
            and self.policy is not None
        )


def _reject(
    trace_id: str,
    error: str,
) -> Stage3Result:

    logger.warning(
        "Stage 3 rejected: %s",
        error,
    )

    return Stage3Result(
        trace_id=trace_id,
        outcome=ValidationOutcome(
            passed=False,
            errors=(error,),
        ),
    )


def build_trusted_policy(
    request: GatewayRequest,
    database_id: str,
    context_provider: SQLContextProvider,
    settings: SQLValidationSettings,
) -> tuple[SQLPolicy, FreshnessEvidence]:

    context = context_provider.load_context(
        request,
        database_id,
    )

    if not isinstance(context, TrustedSQLContext):
        raise PolicyBuildError(
            "TRUSTED_CONTEXT_REQUIRED"
        )

    if context.tenant_id != request.tenant_id:
        raise PolicyBuildError(
            "CONTEXT_TENANT_MISMATCH"
        )

    if context.user_id != request.user_id:
        raise PolicyBuildError(
            "CONTEXT_USER_MISMATCH"
        )

    if context.database_id != database_id:
        raise PolicyBuildError(
            "CONTEXT_DATABASE_MISMATCH"
        )

    metadata = ValidatedMetadata.model_validate(
        context.metadata.model_dump(
            mode="python",
            warnings="error",
        )
    )

    authorization = AuthorizationGrant.model_validate(
        context.authorization.model_dump(
            mode="python",
            warnings="error",
        )
    )

    freshness = FreshnessEvidence.model_validate(
        context.freshness.model_dump(
            mode="python",
            warnings="error",
        )
    )

    if metadata.database_id != database_id:
        raise PolicyBuildError(
            "METADATA_DATABASE_MISMATCH"
        )

    if authorization.database_id != database_id:
        raise PolicyBuildError(
            "AUTHORIZATION_DATABASE_MISMATCH"
        )

    policy = build_sql_policy(
        request,
        metadata,
        authorization,
        settings=settings,
    )

    if not policy.identity_bound:
        raise PolicyBuildError(
            "BOUND_POLICY_REQUIRED"
        )

    return policy, freshness


def _validate_stage3(
    request: GatewayRequest,
    query: CompiledQuery,
    *,
    database_id: str,
    context_provider: SQLContextProvider,
    settings: SQLValidationSettings,
) -> Stage3Result:
    """Validate Cube-generated SQL before execution.

    This function never executes SQL.
    """

    started = monotonic()
    trace_id = "unknown"

    try:

        if not isinstance(request, GatewayRequest):
            return _reject(
                trace_id,
                "INVALID_GATEWAY_REQUEST",
            )

        request = GatewayRequest.model_validate(
            request.model_dump(
                mode="python",
                warnings="error",
            )
        )

        trace_id = request.trace_id

        if not isinstance(query, CompiledQuery):
            return _reject(
                trace_id,
                "INVALID_COMPILED_QUERY",
            )

        query = CompiledQuery.model_validate(
            query.model_dump(
                mode="python",
                warnings="error",
            )
        )

        if request.trace_id != query.trace_id:
            return _reject(
                trace_id,
                "TRACE_ID_MISMATCH",
            )

        if (
            type(database_id) is not str
            or not database_id.strip()
        ):
            return _reject(
                trace_id,
                "DATABASE_ID_REQUIRED",
            )

        if not isinstance(
            settings,
            SQLValidationSettings,
        ):
            return _reject(
                trace_id,
                "INVALID_VALIDATION_SETTINGS",
            )

        settings = SQLValidationSettings.model_validate(
            settings.model_dump(
                mode="python",
                warnings="error",
            )
        )

        policy, freshness = build_trusted_policy(
            request,
            database_id,
            context_provider,
            settings,
        )

        freshness_config = settings.freshness_config()

        freshness_remaining_seconds(
            policy,
            freshness,
            freshness_config,
        )

        deadline = min(
            freshness.metadata_verified_at
            + freshness_config.max_metadata_age_seconds,
            freshness.authorization_verified_at
            + freshness_config.max_authorization_age_seconds,
        )

        outcome, approval = approve_sql(
            request,
            query,
            policy,
            expires_no_later_than=deadline,
        )

        if not outcome.passed or approval is None:

            logger.warning(
                "Stage 3 SQL validation rejected"
            )

            return Stage3Result(
                trace_id=trace_id,
                outcome=(
                    outcome
                    if not outcome.passed
                    else ValidationOutcome(
                        passed=False,
                        errors=("APPROVAL_REQUIRED",),
                    )
                ),
            )

        freshness_remaining_seconds(
            policy,
            freshness,
            freshness_config,
        )

        logger.info(
            "Stage 3 approved; duration_ms=%.3f",
            (monotonic() - started) * 1000,
        )

        return Stage3Result(
            trace_id=trace_id,
            outcome=outcome,
            approved_query=query,
            approval=approval,
            policy=policy,
        )

    except FreshnessError:
        return _reject(
            trace_id,
            "FRESHNESS_VALIDATION_FAILED",
        )

    except PolicyBuildError:
        return _reject(
            trace_id,
            "TRUSTED_POLICY_REJECTED",
        )

    except Exception:
        return _reject(
            trace_id,
            "STAGE3_INTERNAL_ERROR",
        )



def verify_stage3_for_execution(
    result: Stage3Result,
    request: GatewayRequest,
    query: CompiledQuery,
    *,
    actual_database_id: str,
    context_provider: SQLContextProvider,
    settings: SQLValidationSettings,
) -> ValidationOutcome:
    """Verify approval immediately before SQL execution."""

    from .sql_approval import verify_approval

    def rejected(code: str) -> ValidationOutcome:
        return ValidationOutcome(
            passed=False,
            errors=(code,),
        )

    try:

        if not isinstance(result, Stage3Result):
            return rejected("STAGE3_RESULT_REQUIRED")

        if not result.passed:
            return rejected("STAGE3_APPROVAL_REQUIRED")

        if not isinstance(request, GatewayRequest):
            return rejected("INVALID_GATEWAY_REQUEST")

        if not isinstance(query, CompiledQuery):
            return rejected("INVALID_COMPILED_QUERY")

        if not isinstance(settings, SQLValidationSettings):
            return rejected("INVALID_VALIDATION_SETTINGS")

        settings = SQLValidationSettings.model_validate(
            settings.model_dump(
                mode="python",
                warnings="error",
            )
        )

        if (
            type(actual_database_id) is not str
            or not actual_database_id.strip()
        ):
            return rejected("EXECUTION_DATABASE_REQUIRED")

        if (
            result.trace_id != request.trace_id
            or query.trace_id != request.trace_id
        ):
            return rejected("EXECUTION_TRACE_MISMATCH")

        if result.approved_query != query:
            return rejected("APPROVED_QUERY_MODIFIED")

        if result.policy.database_id != actual_database_id:
            return rejected("EXECUTION_DATABASE_MISMATCH")

        current_policy, freshness = build_trusted_policy(
            request,
            actual_database_id,
            context_provider,
            settings,
        )

        freshness_remaining_seconds(
            current_policy,
            freshness,
            settings.freshness_config(),
        )

        if not verify_approval(
            result.approval,
            request,
            query,
            current_policy,
        ):
            return rejected("EXECUTION_APPROVAL_INVALID")

        logger.info(
            "Stage 3 execution verification passed"
        )

        return ValidationOutcome(
            passed=True,
            errors=(),
        )

    except FreshnessError:
        return rejected("EXECUTION_FRESHNESS_FAILED")

    except PolicyBuildError:
        return rejected("EXECUTION_POLICY_REJECTED")

    except Exception:
        return rejected("EXECUTION_VERIFICATION_ERROR")




def validate_stage3(
    request: GatewayRequest,
    query: CompiledQuery,
    *,
    database_id: str,
    context_provider: SQLContextProvider,
    settings: SQLValidationSettings,
) -> Stage3Result:
    """Public, audited Stage 3 validation entry point."""

    started = monotonic()

    result = _validate_stage3(
        request,
        query,
        database_id=database_id,
        context_provider=context_provider,
        settings=settings,
    )

    if not isinstance(request, GatewayRequest):
        return result

    try:

        emit_audit_event(
            request=request,
            policy=result.policy,
            outcome=result.outcome,
            duration_ms=(
                monotonic() - started
            ) * 1000,
            approval=result.approval,
        )

    except Exception:

        return Stage3Result(
            trace_id=result.trace_id,
            outcome=ValidationOutcome(
                passed=False,
                errors=("AUDIT_LOGGING_FAILED",),
            ),
        )

    return result
