"""Build SQL validation policies from trusted metadata and access grants.

This module does not grant permissions, retrieve credentials,
execute SQL, or trust LLM-generated authorization decisions.
"""

from typing import Literal

from pydantic import Field

from .contracts import GatewayRequest
from .sql_policy import (
    PolicyModel,
    SQLPolicy,
    TablePolicy,
    ScopeConstraint,
)
from .sql_approval import fingerprint
from .sql_config import SQLValidationSettings


class PolicyBuildError(ValueError):
    """Raised when a trusted SQL policy cannot be constructed."""


class MetadataTable(PolicyModel):

    schema_name: str = Field(min_length=1)
    table_name: str = Field(min_length=1)

    columns: frozenset[str] = Field(
        min_length=1
    )


class ValidatedMetadata(PolicyModel):

    tenant_id: str = Field(min_length=1)
    database_id: str = Field(min_length=1)
    metadata_version: str = Field(min_length=1)

    dialect: Literal["postgres"] = "postgres"

    tables: tuple[MetadataTable, ...] = Field(
        min_length=1
    )


class TableGrant(PolicyModel):

    schema_name: str = Field(min_length=1)
    table_name: str = Field(min_length=1)

    allowed_columns: frozenset[str] = Field(
        min_length=1
    )


class AuthorizationGrant(PolicyModel):

    grant_id: str = Field(min_length=1)
    grant_version: str = Field(min_length=1)

    tenant_id: str = Field(min_length=1)
    user_id: str = Field(min_length=1)
    database_id: str = Field(min_length=1)

    tables: tuple[TableGrant, ...] = Field(
        min_length=1
    )

    scope_mode: Literal[
        "required_predicates",
        "database_enforced",
        "unrestricted_approved",
    ]

    required_scope: tuple[ScopeConstraint, ...] = ()

    allowed_functions: frozenset[str] | None = None

    allowed_cast_types: frozenset[str] | None = None

    max_rows: int = Field(
        default=10000,
        ge=1,
        le=100000,
    )


def validate_identifier(name: str) -> None:

    if (
        not name
        or "\x00" in name
        or len(name.encode("utf-8")) > 63
    ):
        raise PolicyBuildError(
            "INVALID_METADATA_IDENTIFIER"
        )


def table_key(table) -> tuple[str, str]:

    return (
        table.schema_name,
        table.table_name,
    )


def index_tables(tables, duplicate_error):

    indexed = {}

    for table in tables:

        validate_identifier(table.schema_name)
        validate_identifier(table.table_name)

        key = table_key(table)

        if key in indexed:
            raise PolicyBuildError(
                duplicate_error
            )

        indexed[key] = table

    return indexed


def build_sql_policy(
    request: GatewayRequest,
    metadata: ValidatedMetadata,
    authorization: AuthorizationGrant,
    *,
    settings: SQLValidationSettings | None = None,
) -> SQLPolicy:
    """Construct a policy without expanding granted permissions."""

    if not isinstance(metadata, ValidatedMetadata):
        raise PolicyBuildError(
            "VALIDATED_METADATA_REQUIRED"
        )

    if not isinstance(
        authorization,
        AuthorizationGrant,
    ):
        raise PolicyBuildError(
            "AUTHORIZATION_GRANT_REQUIRED"
        )

    # Bind metadata and authorization to the same
    # authenticated tenant, user and database.

    if (
        request.tenant_id != metadata.tenant_id
        or request.tenant_id != authorization.tenant_id
    ):
        raise PolicyBuildError(
            "METADATA_TENANT_MISMATCH"
        )

    if request.user_id != authorization.user_id:
        raise PolicyBuildError(
            "AUTHORIZATION_USER_MISMATCH"
        )

    if metadata.database_id != authorization.database_id:
        raise PolicyBuildError(
            "AUTHORIZATION_DATABASE_MISMATCH"
        )

    # Database-enforced access is not supported
    # until execution-layer verification exists.

    if authorization.scope_mode == "database_enforced":
        raise PolicyBuildError(
            "DATABASE_SCOPE_VERIFICATION_REQUIRED"
        )

    metadata_index = index_tables(
        metadata.tables,
        "DUPLICATE_METADATA_TABLE",
    )

    grant_index = index_tables(
        authorization.tables,
        "DUPLICATE_TABLE_GRANT",
    )

    for table in metadata.tables:

        for column in table.columns:
            validate_identifier(column)

    approved_tables = []

    for key in sorted(grant_index):

        grant = grant_index[key]
        physical_table = metadata_index.get(key)

        if physical_table is None:
            raise PolicyBuildError(
                "GRANTED_TABLE_NOT_IN_METADATA"
            )

        for column in grant.allowed_columns:
            validate_identifier(column)

        if not grant.allowed_columns.issubset(
            physical_table.columns
        ):
            raise PolicyBuildError(
                "GRANTED_COLUMN_NOT_IN_METADATA"
            )

        approved_tables.append(
            TablePolicy(
                schema_name=grant.schema_name,
                table_name=grant.table_name,
                allowed_columns=grant.allowed_columns,
            )
        )

    approved_index = {
        table_key(table): table
        for table in approved_tables
    }

    scoped_tables = set()

    for constraint in authorization.required_scope:

        key = (
            constraint.schema_name,
            constraint.table_name,
        )

        table = approved_index.get(key)

        if table is None:
            raise PolicyBuildError(
                "SCOPE_TABLE_NOT_AUTHORIZED"
            )

        if constraint.column_name not in table.allowed_columns:
            raise PolicyBuildError(
                "SCOPE_COLUMN_NOT_AUTHORIZED"
            )

        if type(constraint.value) is float:
            raise PolicyBuildError(
                "FLOAT_SCOPE_CONSTRAINT_NOT_SUPPORTED"
            )

        scoped_tables.add(key)

    if authorization.scope_mode == "required_predicates":

        if scoped_tables != set(approved_index):

            raise PolicyBuildError(
                "INCOMPLETE_TABLE_SCOPE_POLICY"
            )

    elif authorization.required_scope:

        raise PolicyBuildError(
            "CONFLICTING_SCOPE_CONFIGURATION"
        )

    # Grants may narrow the supported function and
    # cast allowlists, but cannot expand them.

    default_functions = (
        SQLPolicy.model_fields[
            "allowed_functions"
        ].default
    )

    default_cast_types = (
        SQLPolicy.model_fields[
            "allowed_cast_types"
        ].default
    )

    functions = (
        default_functions
        if authorization.allowed_functions is None
        else authorization.allowed_functions
    )

    casts = (
        default_cast_types
        if authorization.allowed_cast_types is None
        else authorization.allowed_cast_types
    )

    if not functions.issubset(default_functions):
        raise PolicyBuildError(
            "UNSUPPORTED_FUNCTION_GRANT"
        )

    if not casts.issubset(default_cast_types):
        raise PolicyBuildError(
            "UNSUPPORTED_CAST_GRANT"
        )

    # Bind policy identity to metadata and grant
    # contents, including their versions.

    if settings is None:
        settings = SQLValidationSettings(_env_file=None)

    if not isinstance(settings, SQLValidationSettings):
        raise PolicyBuildError(
            "INVALID_VALIDATION_SETTINGS"
        )

    try:
        # Revalidate configuration, including model_copy updates.
        settings = SQLValidationSettings.model_validate(
            settings.model_dump(mode="python", warnings="error")
        )
    except Exception as exc:
        raise PolicyBuildError(
            "INVALID_VALIDATION_SETTINGS"
        ) from exc

    limits = settings.policy_limits()

    limits["max_rows"] = min(
        authorization.max_rows,
        settings.max_rows,
    )

    policy_id = "sql-policy-" + fingerprint({
        "metadata": metadata.model_dump(
            mode="python"
        ),
        "authorization": authorization.model_dump(
            mode="python"
        ),
        "deployment_settings": settings.model_dump(
            mode="python"
        ),
    })

    return SQLPolicy(
        policy_id=policy_id,
        tenant_id=request.tenant_id,
        user_id=authorization.user_id,
        database_id=authorization.database_id,
        grant_id=authorization.grant_id,
        grant_version=authorization.grant_version,
        metadata_version=metadata.metadata_version,
        dialect=metadata.dialect,
        allowed_tables=tuple(approved_tables),
        allowed_functions=functions,
        allowed_cast_types=casts,
        required_scope=authorization.required_scope,
        scope_mode=authorization.scope_mode,
        **limits,
    )
