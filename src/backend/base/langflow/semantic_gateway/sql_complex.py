"""Complex SQL validation for the JAI Semantic Gateway."""

from sqlglot import exp

from .contracts import CompiledQuery
from .sql_policy import SQLPolicy
from .sql_scope_policy import enforce_complex_scope

from .sql_scope import (
    ScopeValidationError,
    identifier_name,
    resolve_scopes,
)


COMPLEX_NODES = frozenset({
    "Exists",
    "Union",
    "Intersect",
    "Except",

    "Join",
    "CTE",
    "With",
    "Subquery",
})


def validate_complex_structure(
    ast: exp.Expr,
    query: CompiledQuery,
    policy: SQLPolicy,
) -> tuple[str, ...]:

    errors = []

    for identifier in ast.find_all(exp.Identifier):
        try:
            identifier_name(identifier)
        except ScopeValidationError as exc:
            errors.append(str(exc))

    allowed_select_args = {
        "expressions",
        "from_",
        "where",
        "group",
        "having",
        "order",
        "limit",
        "distinct",
        "joins",
        "with_",
    }

    for select in ast.find_all(exp.Select):
        for key, value in select.args.items():
            if value and key not in allowed_select_args:
                errors.append(
                    f"UNSUPPORTED_SELECT_CLAUSE: {key}"
                )

    for table in ast.find_all(exp.Table):
        if any(
            value
            for key, value in table.args.items()
            if key not in {"this", "db", "alias"}
        ):
            errors.append(
                "UNSUPPORTED_TABLE_REFERENCE"
            )

    for alias in ast.find_all(exp.TableAlias):
        if alias.args.get("columns"):
            errors.append(
                "TABLE_COLUMN_ALIAS_NOT_SUPPORTED"
            )

    # Explicit INNER and OUTER JOIN support.
    # Every join must have an ON condition.
    # Mandatory row scope is independently enforced
    # for each physical source in its own SELECT.

    for join in ast.find_all(exp.Join):

        side = str(
            join.args.get("side") or ""
        ).upper()

        kind = str(
            join.args.get("kind") or ""
        ).upper()

        allowed_join = (
            (
                side == ""
                and kind in {"", "INNER"}
            )
            or
            (
                side in {"LEFT", "RIGHT", "FULL"}
                and kind in {"", "OUTER"}
            )
        )

        if not allowed_join:
            errors.append("JOIN_TYPE_NOT_SUPPORTED")

        if (
            join.args.get("method")
            or join.args.get("using")
            or join.args.get("on") is None
        ):
            errors.append("JOIN_CONDITION_NOT_SUPPORTED")

        if any(
            value
            for key, value in join.args.items()
            if key not in {
                "this",
                "on",
                "kind",
                "side",
            }
        ):
            errors.append("JOIN_OPTION_NOT_SUPPORTED")

    # Validate set operations recursively.
    allowed_set_types = (
        exp.Union,
        exp.Intersect,
        exp.Except,
    )

    for operation in ast.find_all(exp.SetOperation):

        if not isinstance(operation, allowed_set_types):
            errors.append("SET_OPERATION_NOT_SUPPORTED")

        allowed_set_args = {
            "this",
            "expression",
            "distinct",
            "order",
            "limit",
            "with_",
        }

        for key, value in operation.args.items():
            if value and key not in allowed_set_args:
                errors.append(
                    f"UNSUPPORTED_SET_OPTION: {key}"
                )

        for branch in (
            operation.this,
            operation.expression,
        ):
            if not isinstance(
                branch,
                (exp.Select, *allowed_set_types),
            ):
                errors.append("INVALID_SET_BRANCH")

        # Both branches must expose the same
        # number of output columns.
        left_columns = operation.this.selects
        right_columns = operation.expression.selects

        if len(left_columns) != len(right_columns):
            errors.append("SET_COLUMN_COUNT_MISMATCH")

        # PostgreSQL set-level ORDER BY must reference
        # an output column or its ordinal position.
        order = operation.args.get("order")

        if order is not None:

            output_names = {
                item.alias_or_name
                for item in left_columns
                if item.alias_or_name
            }

            for ordered in order.expressions:

                value = ordered.this

                if isinstance(value, exp.Column):

                    if (
                        value.table
                        or value.name not in output_names
                    ):
                        errors.append(
                            "INVALID_SET_ORDER_COLUMN"
                        )

                elif isinstance(value, exp.Literal):

                    if (
                        value.is_string
                        or not value.is_int
                        or not 1 <= int(value.this)
                        <= len(left_columns)
                    ):
                        errors.append(
                            "INVALID_SET_ORDER_POSITION"
                        )

                else:
                    errors.append(
                        "UNSUPPORTED_SET_ORDER_EXPRESSION"
                    )

    for with_clause in ast.find_all(exp.With):
        if with_clause.args.get("recursive"):
            errors.append("RECURSIVE_CTE_NOT_SUPPORTED")

    for cte in ast.find_all(exp.CTE):
        if not isinstance(
            cte.this,
            (exp.Select, exp.Union,
             exp.Intersect, exp.Except),
        ):
            errors.append("INVALID_CTE_BODY")

    # Validate derived, scalar and membership subqueries.
    # Validate EXISTS and NOT EXISTS subqueries.
    for exists in ast.find_all(exp.Exists):

        if not isinstance(
            exists.this,
            (exp.Select, exp.Union,
             exp.Intersect, exp.Except),
        ):
            errors.append("INVALID_EXISTS_BODY")

        for key, value in exists.args.items():
            if value and key != "this":
                errors.append(
                    f"UNSUPPORTED_EXISTS_OPTION: {key}"
                )

    for subquery in ast.find_all(exp.Subquery):

        parent = subquery.parent

        if not isinstance(
            subquery.this,
            (exp.Select, exp.Union,
             exp.Intersect, exp.Except),
        ):
            errors.append("INVALID_SUBQUERY_BODY")
            continue

        if isinstance(parent, (exp.From, exp.Join)):

            if not subquery.alias:
                errors.append("DERIVED_TABLE_ALIAS_REQUIRED")

        else:

            # Restrict expression subqueries to explicitly
            # supported scalar and membership contexts.
            allowed_parents = (
                exp.Select,
                exp.Alias,
                exp.EQ,
                exp.NEQ,
                exp.GT,
                exp.GTE,
                exp.LT,
                exp.LTE,
                exp.In,
                exp.Add,
                exp.Sub,
                exp.Mul,
                exp.Div,
            )

            if not isinstance(parent, allowed_parents):
                errors.append("UNSUPPORTED_SUBQUERY_CONTEXT")

            if subquery.args.get("alias"):
                errors.append("INVALID_SCALAR_SUBQUERY_ALIAS")

            if len(subquery.this.selects) != 1:
                errors.append("SUBQUERY_COLUMN_COUNT_INVALID")

            if isinstance(parent, exp.In):
                if parent.args.get("query") is not subquery:
                    errors.append("INVALID_MEMBERSHIP_SUBQUERY")

    # Check all limits, including nested SELECT limits.
    for limit in ast.find_all(exp.Limit):

        value = limit.expression

        if (
            not isinstance(value, exp.Literal)
            or value.is_string
            or not value.is_int
        ):
            errors.append("LITERAL_LIMIT_REQUIRED")

        elif not 1 <= int(value.this) <= policy.max_rows:
            errors.append("ROW_LIMIT_EXCEEDED")

        if any(
            value
            for key, value in limit.args.items()
            if key != "expression"
        ):
            errors.append("UNSUPPORTED_LIMIT_OPTIONS")

    if errors:
        return tuple(dict.fromkeys(errors))

    try:
        resolution = resolve_scopes(ast, policy)

        scope_errors = enforce_complex_scope(
            resolution,
            query,
            policy,
        )

        if scope_errors:
            return scope_errors

    except ScopeValidationError as exc:
        return (str(exc),)

    return ()
