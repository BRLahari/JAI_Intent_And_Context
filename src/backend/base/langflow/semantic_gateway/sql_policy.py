"""Trusted SQL validation policies for the JAI Semantic Gateway."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class PolicyModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
    )


class TablePolicy(PolicyModel):
    """Approved physical table and accessible columns."""

    schema_name: str = Field(min_length=1)
    table_name: str = Field(min_length=1)
    allowed_columns: frozenset[str] = Field(min_length=1)


class ScopeConstraint(PolicyModel):
    """Mandatory restriction supplied by trusted application code."""

    schema_name: str = Field(min_length=1)
    table_name: str = Field(min_length=1)
    column_name: str = Field(min_length=1)

    operator: Literal["=", ">=", "<=", ">", "<"] = "="
    value: str | int | float | bool


class SQLPolicy(PolicyModel):
    """Database-specific policy consumed by the SQL validator."""

    policy_id: str = Field(min_length=1)
    tenant_id: str = Field(min_length=1)

    # Identity binding for dynamically generated policies.
    # Unbound policies remain available for low-level tests.
    user_id: str | None = Field(default=None, min_length=1)
    database_id: str | None = Field(default=None, min_length=1)
    grant_id: str | None = Field(default=None, min_length=1)
    grant_version: str | None = Field(default=None, min_length=1)
    metadata_version: str | None = Field(default=None, min_length=1)

    @property
    def identity_bound(self) -> bool:
        return all((
            self.user_id,
            self.database_id,
            self.grant_id,
            self.grant_version,
            self.metadata_version,
        ))

    dialect: Literal["postgres"] = "postgres"

    allowed_tables: tuple[TablePolicy, ...] = Field(min_length=1)

    allowed_functions: frozenset[str] = frozenset({
        "ARRAY_AGG",
        "CEIL",
        "CONCAT",
        "CORR",
        "COVAR_POP",
        "COVAR_SAMP",
        "CURRENT_DATE",
        "CURRENT_TIMESTAMP",
        "EXP",
        "EXTRACT",
        "FLOOR",
        "GREATEST",
        "GROUP_CONCAT",
        "LEAST",
        "LEFT",
        "LENGTH",
        "LN",
        "LOG",
        "LOGICAL_AND",
        "LOGICAL_OR",
        "LOWER",
        "PERCENTILE_DISC",
        "POWER",
        "REPLACE",
        "RIGHT",
        "SPLIT_PART",
        "SQRT",
        "STR_TO_DATE",
        "SUBSTRING",
        "TIME_TO_STR",
        "TRIM",
        "UPPER",

        # Advanced analytical functions
        "ROW_NUMBER",
        "RANK",
        "DENSE_RANK",
        "LAG",
        "LEAD",
        "PERCENTILE_CONT",
        "STDDEV",
        "STDDEV_POP",
        "VARIANCE",
        "VARIANCE_POP",

        "SUM",
        "COUNT",
        "AVG",
        "MIN",
        "MAX",
        "ROUND",
        "ABS",
        "COALESCE",
        "NULLIF",
        "TIMESTAMP_TRUNC",
        "DATE_TRUNC",
    })

    allowed_cast_types: frozenset[str] = frozenset({
        "DATE",
        "TIMESTAMP",
        "TIMESTAMPTZ",
        "INT",
        "BIGINT",
        "DECIMAL",
        "DOUBLE",
        "TEXT",
        "BOOLEAN",
    })

    required_scope: tuple[ScopeConstraint, ...] = ()

    # Explicitly declare how row-level access is controlled.
    scope_mode: Literal[
        "required_predicates",
        "database_enforced",
        "unrestricted_approved",
    ]

    max_rows: int = Field(default=10000, ge=1, le=100000)
    max_sql_length: int = Field(default=100000, ge=1)
    # Structural complexity limits.
    max_sql_tokens: int = Field(
        default=20000, ge=1, le=100000
    )

    max_numeric_literal_chars: int = Field(
        default=256, ge=1, le=4096
    )

    max_numeric_exponent: int = Field(
        default=1000, ge=1, le=10000
    )

    max_ast_depth: int = Field(
        default=100, ge=1, le=500
    )

    max_selects: int = Field(
        default=50, ge=1, le=500
    )

    max_joins: int = Field(
        default=20, ge=0, le=100
    )

    max_ctes: int = Field(
        default=20, ge=0, le=100
    )

    max_subqueries: int = Field(
        default=30, ge=0, le=200
    )

    max_set_operations: int = Field(
        default=20, ge=0, le=100
    )

    # Approval validity period.
    approval_ttl_seconds: int = Field(
        default=300, ge=1, le=3600
    )

    max_ast_nodes: int = Field(default=5000, ge=1)
    # Static expression and parameter resource limits.
    max_power_exponent: int = Field(
        default=1000, ge=1, le=100000
    )

    max_window_offset: int = Field(
        default=10000, ge=0, le=1000000
    )

    max_parameter_bytes: int = Field(
        default=65536, ge=1, le=1048576
    )

    max_total_parameter_bytes: int = Field(
        default=1048576, ge=1, le=16777216
    )

    max_parameters: int = Field(default=100, ge=0)

    require_limit: Literal[True] = True

    @model_validator(mode="after")
    def validate_policy(self):

        identity_fields = (
            self.user_id,
            self.database_id,
            self.grant_id,
            self.grant_version,
            self.metadata_version,
        )

        if any(value is not None for value in identity_fields):
            if not self.identity_bound:
                raise ValueError(
                    "Incomplete policy identity binding"
                )

        tables = {
            (table.schema_name, table.table_name): table
            for table in self.allowed_tables
        }

        if len(tables) != len(self.allowed_tables):
            raise ValueError("Duplicate table policies")

        if (
            self.scope_mode == "required_predicates"
            and not self.required_scope
        ):
            raise ValueError("Mandatory scope constraints are missing")

        for constraint in self.required_scope:
            key = (
                constraint.schema_name,
                constraint.table_name,
            )

            table = tables.get(key)

            if table is None:
                raise ValueError(
                    "Scope constraint references an unauthorised table"
                )

            if constraint.column_name not in table.allowed_columns:
                raise ValueError(
                    "Scope constraint references an unauthorised column"
                )

        return self

    def get_table_policy(
        self,
        schema_name: str,
        table_name: str,
    ) -> TablePolicy | None:

        for table in self.allowed_tables:
            if (
                table.schema_name == schema_name
                and table.table_name == table_name
            ):
                return table

        return None
