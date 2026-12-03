"""Additional PostgreSQL syntax and expression safeguards."""

from decimal import Decimal, InvalidOperation

import sqlglot
from sqlglot import exp

from .contracts import CompiledQuery
from .sql_policy import SQLPolicy
from .sql_scope import identifier_name
from .sql_expression_security import resolve_numeric_value


SAFE_CAST_TYPES = frozenset({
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


def validate_raw_syntax(
    sql: str,
    ast: exp.Expr,
    policy: SQLPolicy,
) -> tuple[str, ...]:

    errors = []

    try:
        tokens = sqlglot.tokenize(
            sql,
            read="postgres",
        )

    except Exception:
        return ("SQL_TOKENIZATION_FAILED",)

    if len(tokens) > policy.max_sql_tokens:
        return ("SQL_TOKEN_LIMIT_EXCEEDED",)

    stack = []

    for index, token in enumerate(tokens):

        kind = token.token_type.name

        previous = (
            tokens[index - 1]
            if index > 0
            else None
        )

        previous_kind = (
            previous.token_type.name
            if previous is not None
            else ""
        )

        if kind == "L_PAREN":

            is_cast = (
                previous is not None
                and previous.text.upper() == "CAST"
                and previous_kind != "IDENTIFIER"
            )

            stack.append(is_cast)

        elif kind == "R_PAREN":

            if stack:
                stack.pop()

        elif kind == "IDENTIFIER":

            if previous_kind == "DCOLON":
                errors.append(
                    "QUOTED_CAST_TYPE_NOT_SUPPORTED"
                )

            if (
                previous_kind == "ALIAS"
                and stack
                and stack[-1]
            ):
                errors.append(
                    "QUOTED_CAST_TYPE_NOT_SUPPORTED"
                )

    # Every ordinary multiplication or wildcard must
    # remain represented in the parsed expression.
    raw_stars = sum(
        token.token_type.name == "STAR"
        for token in tokens
    )

    ast_stars = sum(
        isinstance(node, (exp.Star, exp.Mul))
        for node in ast.walk()
    )

    if raw_stars != ast_stars:
        errors.append(
            "UNREPRESENTED_STAR_SYNTAX"
        )

    return tuple(dict.fromkeys(errors))


def validate_numeric_literals(
    ast: exp.Expr,
    policy: SQLPolicy,
) -> tuple[str, ...]:

    errors = []

    for literal in ast.find_all(exp.Literal):

        if literal.is_string:
            continue

        raw = str(literal.this)

        if len(raw) > policy.max_numeric_literal_chars:

            errors.append(
                "NUMERIC_LITERAL_LENGTH_EXCEEDED"
            )

            continue

        try:
            value = Decimal(raw)

            if not value.is_finite():

                errors.append(
                    "INVALID_NUMERIC_LITERAL"
                )

                continue

            exponent = value.as_tuple().exponent

            if (
                abs(exponent)
                > policy.max_numeric_exponent
                or abs(value.adjusted())
                > policy.max_numeric_exponent
            ):

                errors.append(
                    "NUMERIC_LITERAL_EXPONENT_EXCEEDED"
                )

        except (InvalidOperation, ValueError, OverflowError):

            errors.append(
                "INVALID_NUMERIC_LITERAL"
            )

    return tuple(dict.fromkeys(errors))


def validate_navigation_offsets(
    ast: exp.Expr,
    query: CompiledQuery,
    policy: SQLPolicy,
) -> tuple[str, ...]:

    errors = []

    for function in ast.find_all(exp.Lag, exp.Lead):

        offset = function.args.get("offset")

        if offset is None:
            continue

        value = resolve_numeric_value(
            offset,
            query.parameters,
        )

        if value is None:

            errors.append(
                "NAVIGATION_OFFSET_NOT_STATICALLY_BOUNDED"
            )

            continue

        if value.copy_abs() > policy.max_window_offset:

            errors.append(
                "NAVIGATION_OFFSET_LIMIT_EXCEEDED"
            )

            continue

        if value != value.to_integral_value():

            errors.append(
                "NAVIGATION_OFFSET_INTEGER_REQUIRED"
            )

    return tuple(dict.fromkeys(errors))


def validate_group_aliases(
    ast: exp.Expr,
) -> tuple[str, ...]:

    errors = []

    for select in ast.find_all(exp.Select):

        group = select.args.get("group")

        if group is None:
            continue

        aliases = set()

        for item in select.expressions:

            if not isinstance(item, exp.Alias):
                continue

            name = identifier_name(
                item.args["alias"]
            )

            value = item.this

            # A direct column with the same output name
            # does not introduce a different expression.
            if (
                isinstance(value, exp.Column)
                and identifier_name(value.this) == name
            ):
                continue

            aliases.add(name)

        for column in group.find_all(exp.Column):

            if column.table:
                continue

            if identifier_name(column.this) in aliases:

                errors.append(
                    "AMBIGUOUS_GROUP_OUTPUT_ALIAS"
                )

    return tuple(dict.fromkeys(errors))


def validate_final_security(
    ast: exp.Expr,
    query: CompiledQuery,
    policy: SQLPolicy,
) -> tuple[str, ...]:

    errors = []

    errors.extend(
        validate_raw_syntax(
            query.sql,
            ast,
            policy,
        )
    )

    errors.extend(
        validate_numeric_literals(
            ast,
            policy,
        )
    )

    errors.extend(
        validate_navigation_offsets(
            ast,
            query,
            policy,
        )
    )

    errors.extend(
        validate_group_aliases(ast)
    )

    for cast in ast.find_all(exp.Cast):

        target = cast.args.get("to")

        if isinstance(target, exp.DataType):

            if target.this.name not in SAFE_CAST_TYPES:

                errors.append(
                    "UNSUPPORTED_BUILTIN_CAST_TYPE"
                )

    return tuple(dict.fromkeys(errors))
