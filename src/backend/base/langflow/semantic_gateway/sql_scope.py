"""Trusted metadata and SQL scope resolution for JAI."""

from dataclasses import dataclass

from sqlglot import exp
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import Scope, traverse_scope
from sqlglot.schema import MappingSchema

from .sql_policy import SQLPolicy


class ScopeValidationError(ValueError):
    """Raised when SQL scope cannot be safely resolved."""


@dataclass(frozen=True)
class PhysicalSource:
    scope_index: int
    alias: str
    schema_name: str
    table_name: str


@dataclass(frozen=True)
class ScopeResolution:
    expression: exp.Expr
    scopes: tuple[Scope, ...]
    physical_sources: tuple[PhysicalSource, ...]


def identifier_name(node) -> str:
    """Resolve PostgreSQL identifier casing."""

    if not isinstance(node, exp.Identifier):
        raise ScopeValidationError("INVALID_IDENTIFIER")

    name = node.name

    if not name or len(name.encode("utf-8")) > 63:
        raise ScopeValidationError(
            "UNSUPPORTED_IDENTIFIER_LENGTH"
        )

    if node.args.get("quoted"):
        return name

    if not name.isascii():
        raise ScopeValidationError(
            "UNSUPPORTED_UNQUOTED_IDENTIFIER"
        )

    return name.lower()


def build_metadata_schema(policy: SQLPolicy) -> MappingSchema:
    """Construct SQLGlot metadata from trusted policy.

    UNKNOWN is intentional: this module resolves names,
    not physical database types.
    """

    metadata = {}

    for table in policy.allowed_tables:
        schema = metadata.setdefault(
            table.schema_name, {}
        )

        schema[table.table_name] = {
            column: "UNKNOWN"
            for column in sorted(table.allowed_columns)
        }

    return MappingSchema(
        schema=metadata,
        dialect="postgres",
        normalize=False,
    )


def inspect_sources(
    scopes: tuple[Scope, ...],
    policy: SQLPolicy,
) -> tuple[PhysicalSource, ...]:

    physical_sources = []

    for index, scope in enumerate(scopes):

        for alias, (_, source) in (
            scope.selected_sources.items()
        ):

            # Derived tables and CTEs are inspected
            # separately through their own scopes.
            if isinstance(source, Scope):
                continue

            if not isinstance(source, exp.Table):
                raise ScopeValidationError(
                    "UNSUPPORTED_SOURCE_TYPE"
                )

            if source.args.get("catalog"):
                raise ScopeValidationError(
                    "CROSS_DATABASE_REFERENCE"
                )

            if not source.args.get("db"):
                raise ScopeValidationError(
                    "SCHEMA_QUALIFIED_TABLE_REQUIRED"
                )

            schema_name = identifier_name(
                source.args["db"]
            )

            table_name = identifier_name(source.this)

            table_policy = policy.get_table_policy(
                schema_name,
                table_name,
            )

            if table_policy is None:
                raise ScopeValidationError(
                    "TABLE_NOT_ALLOWED"
                )

            physical_sources.append(
                PhysicalSource(
                    scope_index=index,
                    alias=alias,
                    schema_name=schema_name,
                    table_name=table_name,
                )
            )

    return tuple(physical_sources)


def validate_original_columns(
    scopes: tuple[Scope, ...],
    policy: SQLPolicy,
) -> None:
    """Prevent unsafe inference from partial column metadata."""

    for scope in scopes:

        expression = scope.expression
        selected = scope.selected_sources

        # Set-operation output references are validated
        # separately by the set-operation validator.
        if isinstance(expression, exp.SetOperation):
            continue

        if not isinstance(expression, exp.Select):
            raise ScopeValidationError(
                "UNSUPPORTED_COLUMN_SCOPE"
            )

        projections = {}

        for item in expression.expressions:

            if isinstance(item, exp.Alias):
                name = identifier_name(item.args["alias"])

            elif isinstance(item, exp.Column):
                name = identifier_name(item.this)

            else:
                continue

            projections[name] = (
                projections.get(name, 0) + 1
            )

        if (
            scope.is_cte
            or scope.is_derived_table
        ):
            if any(
                count > 1
                for count in projections.values()
            ):
                raise ScopeValidationError(
                    "AMBIGUOUS_DERIVED_OUTPUT"
                )

        order = expression.args.get("order")

        order_columns = set()

        if order is not None:

            for ordered in order.expressions:

                value = ordered.this

                if (
                    isinstance(value, exp.Column)
                    and not value.table
                ):

                    name = identifier_name(value.this)

                    if projections.get(name) == 1:
                        order_columns.add(id(value))

                    elif projections.get(name, 0) > 1:
                        raise ScopeValidationError(
                            "AMBIGUOUS_OUTPUT_ALIAS"
                        )

        # Inspect original columns rather than relying
        # solely on optimizer-generated qualification.
        for column in expression.find_all(exp.Column):

            owner = column.find_ancestor(exp.Select)

            if owner is not expression:
                continue

            if (
                column.args.get("db")
                or column.args.get("catalog")
            ):
                raise ScopeValidationError(
                    "UNSUPPORTED_COLUMN_QUALIFICATION"
                )

            if column.table:

                alias = identifier_name(
                    column.args["table"]
                )

                current = scope
                source = None

                while current is not None:

                    match = current.selected_sources.get(
                        alias
                    )

                    if match is not None:
                        source = match[1]
                        break

                    if not current.can_be_correlated:
                        break

                    current = current.parent

                if isinstance(source, exp.Table):

                    table_policy = policy.get_table_policy(
                        identifier_name(source.args.get("db")),
                        identifier_name(source.this),
                    )

                    if table_policy is None:
                        raise ScopeValidationError(
                            "TABLE_NOT_ALLOWED"
                        )

                    if (
                        identifier_name(column.this)
                        not in table_policy.allowed_columns
                    ):
                        raise ScopeValidationError(
                            "COLUMN_NOT_ALLOWED"
                        )

                elif isinstance(source, Scope):

                    # The derived source's underlying
                    # physical columns are checked separately.
                    pass

                else:
                    raise ScopeValidationError(
                        "UNRESOLVED_COLUMN_SOURCE"
                    )

                continue

            if id(column) in order_columns:
                continue

            if scope.can_be_correlated:
                raise ScopeValidationError(
                    "SUBQUERY_COLUMN_QUALIFICATION_REQUIRED"
                )

            if len(selected) != 1:
                raise ScopeValidationError(
                    "EXPLICIT_COLUMN_QUALIFICATION_REQUIRED"
                )

            source = next(iter(selected.values()))[1]

            # For physical tables, verify the original
            # name directly before optimizer expansion.
            if isinstance(source, exp.Table):

                table_policy = policy.get_table_policy(
                    identifier_name(source.args.get("db")),
                    identifier_name(source.this),
                )

                if table_policy is None:
                    raise ScopeValidationError(
                        "TABLE_NOT_ALLOWED"
                    )

                if (
                    identifier_name(column.this)
                    not in table_policy.allowed_columns
                ):
                    raise ScopeValidationError(
                        "COLUMN_NOT_ALLOWED"
                    )

            elif isinstance(source, Scope):

                # Derived output resolution is checked
                # by SQLGlot after this original-AST check.
                continue

            else:
                raise ScopeValidationError(
                    "UNSUPPORTED_COLUMN_SOURCE"
                )


def normalize_scope_identifiers(
    expression: exp.Expr,
) -> exp.Expr:
    """Normalize a validation copy using PostgreSQL rules."""

    normalized = expression.copy()

    for identifier in normalized.find_all(exp.Identifier):
        name = identifier_name(identifier)
        identifier.set("this", name)

    return normalized


def verify_physical_inventory(
    expression: exp.Expr,
    sources: tuple[PhysicalSource, ...],
    policy: SQLPolicy,
) -> None:
    """Verify physical table references independently."""

    from collections import Counter

    expected = Counter()

    for table in expression.find_all(exp.Table):

        if table.args.get("catalog"):
            raise ScopeValidationError(
                "CROSS_DATABASE_REFERENCE"
            )

        if not table.args.get("db"):
            continue

        schema_name = identifier_name(
            table.args["db"]
        )

        table_name = identifier_name(table.this)

        if policy.get_table_policy(
            schema_name,
            table_name,
        ) is None:
            raise ScopeValidationError(
                "TABLE_NOT_ALLOWED"
            )

        alias_node = table.args.get("alias")

        alias = (
            identifier_name(alias_node.this)
            if alias_node is not None
            else table_name
        )

        expected[
            (schema_name, table_name, alias)
        ] += 1

    actual = Counter(
        (
            source.schema_name,
            source.table_name,
            source.alias,
        )
        for source in sources
    )

    if expected != actual:
        raise ScopeValidationError(
            "PHYSICAL_SOURCE_INVENTORY_MISMATCH"
        )


def resolve_scopes(
    expression: exp.Expr,
    policy: SQLPolicy,
) -> ScopeResolution:
    """Resolve SQL against approved metadata.

    The original SQL expression is never rewritten.
    This function does not execute SQL or grant approval.
    """

    try:
        expression = normalize_scope_identifiers(
            expression
        )

        original_scopes = tuple(
            traverse_scope(expression)
        )

        if not original_scopes:
            raise ScopeValidationError(
                "SQL_SCOPE_NOT_FOUND"
            )

        # Check original physical sources before
        # qualification can transform identifiers.
        original_sources = inspect_sources(
            original_scopes,
            policy,
        )

        verify_physical_inventory(
            expression,
            original_sources,
            policy,
        )

        if not original_sources:
            raise ScopeValidationError(
                "PHYSICAL_SOURCE_REQUIRED"
            )

        validate_original_columns(
            original_scopes,
            policy,
        )

        qualified = qualify(
            expression.copy(),
            dialect="postgres",
            schema=build_metadata_schema(policy),
            expand_stars=False,
            allow_partial_qualification=False,
            validate_qualify_columns=True,
        )

        scopes = tuple(traverse_scope(qualified))

        if not scopes:
            raise ScopeValidationError(
                "QUALIFIED_SCOPE_NOT_FOUND"
            )

        physical_sources = inspect_sources(
            scopes,
            policy,
        )

        verify_physical_inventory(
            qualified,
            physical_sources,
            policy,
        )

        if original_sources != physical_sources:
            raise ScopeValidationError(
                "PHYSICAL_SOURCE_IDENTITY_CHANGED"
            )

        if not physical_sources:
            raise ScopeValidationError(
                "PHYSICAL_SOURCE_REQUIRED"
            )

        for scope in scopes:
            for column in scope.columns:

                if not column.table:

                    # Set-level ORDER BY references the
                    # combined output projection.
                    if isinstance(
                        scope.expression,
                        exp.SetOperation,
                    ):
                        order = scope.expression.args.get("order")

                        if order is not None and any(
                            node is column
                            for node in order.walk()
                        ):
                            output_names = {
                                identifier_name(item.this)
                                if isinstance(item, exp.Column)
                                else identifier_name(item.args["alias"])
                                for item in scope.expression.selects
                                if isinstance(
                                    item,
                                    (exp.Column, exp.Alias),
                                )
                            }

                            if identifier_name(column.this) in output_names:
                                continue

                    raise ScopeValidationError(
                        "UNRESOLVED_COLUMN"
                    )

                # Resolve against selected local sources first.
                selected = scope.selected_sources.get(
                    column.table
                )

                source = (
                    selected[1]
                    if selected is not None
                    else None
                )

                # A correlated subquery may reference an
                # enclosing query, but not sibling scopes.
                if source is None:

                    current = scope

                    while (
                        current.parent is not None
                        and current.can_be_correlated
                    ):

                        current = current.parent

                        selected = current.selected_sources.get(
                            column.table
                        )

                        if selected is not None:
                            source = selected[1]
                            break



                if isinstance(source, Scope):
                    # Qualification resolves derived
                    # output names. Their underlying
                    # physical sources are checked
                    # in their respective scopes.
                    continue

                if not isinstance(source, exp.Table):
                    raise ScopeValidationError(
                        "UNRESOLVED_COLUMN_SOURCE"
                    )

                table_policy = policy.get_table_policy(
                    identifier_name(source.args.get("db")),
                    identifier_name(source.this),
                )

                if table_policy is None:
                    raise ScopeValidationError(
                        "TABLE_NOT_ALLOWED"
                    )

                if identifier_name(
                    column.this
                ) not in table_policy.allowed_columns:
                    raise ScopeValidationError(
                        "COLUMN_NOT_ALLOWED"
                    )

        return ScopeResolution(
            expression=expression,
            scopes=original_scopes,
            physical_sources=original_sources,
        )

    except ScopeValidationError:
        raise

    except Exception as exc:
        raise ScopeValidationError(
            "SQL_SCOPE_RESOLUTION_FAILED"
        ) from exc
