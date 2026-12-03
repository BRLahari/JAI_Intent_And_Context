"""Mandatory row-scope enforcement for complex JAI queries."""

from math import isfinite

from sqlglot import exp

from .contracts import CompiledQuery
from .sql_policy import SQLPolicy
from .sql_scope import (
    ScopeResolution,
    identifier_name,
)


OPERATORS = {
    "=": exp.EQ,
    ">=": exp.GTE,
    "<=": exp.LTE,
    ">": exp.GT,
    "<": exp.LT,
}


def unwrap(node):
    while isinstance(node, exp.Paren):
        node = node.this

    return node


def conjuncts(node):
    """Only unconditional AND predicates establish scope."""

    node = unwrap(node)

    if isinstance(node, exp.And):
        yield from conjuncts(node.this)
        yield from conjuncts(node.expression)
    else:
        yield node


def scalar_value(node, parameters):
    node = unwrap(node)

    if isinstance(node, exp.Parameter):
        value = node.this

        if (
            not isinstance(value, exp.Literal)
            or value.is_string
            or not value.is_int
        ):
            return False, None

        index = int(value.this)

        if not 1 <= index <= len(parameters):
            return False, None

        return True, parameters[index - 1]

    if isinstance(node, exp.Boolean):
        return True, node.this

    if isinstance(node, exp.Literal):

        if node.is_string:
            return True, node.this

        if node.is_int:
            return True, int(node.this)

        try:
            value = float(node.this)
            return isfinite(value), value
        except (TypeError, ValueError):
            return False, None

    return False, None


def predicate_matches(
    predicate,
    source,
    constraint,
    parameters,
):
    expected = OPERATORS[constraint.operator]

    if not isinstance(predicate, expected):
        return False

    column = unwrap(predicate.this)

    if not isinstance(column, exp.Column):
        return False

    if column.args.get("db") or column.args.get("catalog"):
        return False

    if not column.args.get("table"):
        return False

    if identifier_name(
        column.args["table"]
    ) != source.alias:
        return False

    if identifier_name(
        column.this
    ) != constraint.column_name:
        return False

    valid, value = scalar_value(
        predicate.expression,
        parameters,
    )

    return (
        valid
        and type(value) is type(constraint.value)
        and value == constraint.value
    )


def enforce_complex_scope(
    resolution: ScopeResolution,
    query: CompiledQuery,
    policy: SQLPolicy,
) -> tuple[str, ...]:
    """Check each physical table in its own SELECT scope.

    Mandatory predicates must be directly present in the
    WHERE clause of the scope accessing the physical table.
    """

    errors = []

    if policy.scope_mode == "database_enforced":
        return (
            "DATABASE_SCOPE_VERIFICATION_REQUIRED",
        )

    for source in resolution.physical_sources:

        constraints = [
            constraint
            for constraint in policy.required_scope
            if (
                constraint.schema_name
                == source.schema_name
                and constraint.table_name
                == source.table_name
            )
        ]

        if (
            policy.scope_mode == "required_predicates"
            and not constraints
        ):
            errors.append(
                "TABLE_SCOPE_POLICY_MISSING"
            )
            continue

        if not constraints:
            continue

        scope = resolution.scopes[
            source.scope_index
        ]

        # Restricted physical sources must be filtered
        # in independent scopes before an OUTER JOIN.
        joins = scope.expression.args.get("joins") or ()

        has_outer_join = any(
            str(join.args.get("side") or "").upper()
            in {"LEFT", "RIGHT", "FULL"}
            for join in joins
        )

        if has_outer_join:
            errors.append(
                "OUTER_JOIN_REQUIRES_PREFILTERED_SOURCE: "
                f"{source.schema_name}.{source.table_name}"
            )
            continue

        where = scope.expression.args.get("where")

        predicates = (
            tuple(conjuncts(where.this))
            if where is not None
            else ()
        )

        for constraint in constraints:

            matched = any(
                predicate_matches(
                    predicate,
                    source,
                    constraint,
                    query.parameters,
                )
                for predicate in predicates
            )

            if not matched:
                errors.append(
                    "REQUIRED_SCOPE_MISSING: "
                    f"{source.schema_name}."
                    f"{source.table_name}."
                    f"{constraint.column_name}"
                )

    return tuple(dict.fromkeys(errors))
