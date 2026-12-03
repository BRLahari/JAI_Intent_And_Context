"""Structural resource restrictions for JAI Stage 3."""

from sqlglot import exp

from .sql_policy import SQLPolicy


def validate_sql_payload(
    sql: str,
    policy: SQLPolicy,
) -> tuple[str, ...]:

    if "\x00" in sql:
        return ("INVALID_SQL_NULL_BYTE",)

    try:
        size = len(sql.encode("utf-8"))

    except UnicodeError:
        return ("INVALID_SQL_ENCODING",)

    if size > policy.max_sql_length:
        return ("SQL_LENGTH_EXCEEDED",)

    return ()


def validate_ast_resources(
    expression: exp.Expr,
    policy: SQLPolicy,
) -> tuple[str, ...]:

    errors = []

    counters = {
        "nodes": 0,
        "selects": 0,
        "joins": 0,
        "ctes": 0,
        "subqueries": 0,
        "set_operations": 0,
    }

    stack = [(expression, 1)]

    while stack:

        node, depth = stack.pop()

        counters["nodes"] += 1

        if counters["nodes"] > policy.max_ast_nodes:
            return (
                "AST_COMPLEXITY_LIMIT_EXCEEDED",
            )

        if depth > policy.max_ast_depth:
            return (
                "AST_DEPTH_LIMIT_EXCEEDED",
            )

        if isinstance(node, exp.Select):
            counters["selects"] += 1

        if isinstance(node, exp.Join):
            counters["joins"] += 1

        if isinstance(node, exp.CTE):
            counters["ctes"] += 1

        if isinstance(node, (exp.Subquery, exp.Exists)):
            counters["subqueries"] += 1

        if isinstance(node, exp.SetOperation):
            counters["set_operations"] += 1

        for child in node.iter_expressions():

            stack.append(
                (child, depth + 1)
            )

    limits = (
        (
            "selects",
            policy.max_selects,
            "SELECT_COUNT_LIMIT_EXCEEDED",
        ),
        (
            "joins",
            policy.max_joins,
            "JOIN_COUNT_LIMIT_EXCEEDED",
        ),
        (
            "ctes",
            policy.max_ctes,
            "CTE_COUNT_LIMIT_EXCEEDED",
        ),
        (
            "subqueries",
            policy.max_subqueries,
            "SUBQUERY_COUNT_LIMIT_EXCEEDED",
        ),
        (
            "set_operations",
            policy.max_set_operations,
            "SET_OPERATION_LIMIT_EXCEEDED",
        ),
    )

    for name, maximum, error in limits:

        if counters[name] > maximum:
            errors.append(error)

    return tuple(errors)
