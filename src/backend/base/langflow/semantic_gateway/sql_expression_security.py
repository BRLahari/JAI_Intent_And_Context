"""Static PostgreSQL expression security for JAI Stage 3."""

from decimal import Decimal, InvalidOperation
from math import isfinite

import sqlglot
from sqlglot import exp

from .contracts import CompiledQuery
from .sql_policy import SQLPolicy


def validate_token_security(sql: str) -> tuple[str, ...]:
    """Check lexical information lost during AST parsing."""

    try:
        tokens = sqlglot.tokenize(
            sql,
            read="postgres",
        )

    except Exception:
        return ("SQL_TOKENIZATION_FAILED",)

    for index, token in enumerate(tokens[:-1]):

        following = tokens[index + 1]

        if (
            token.token_type.name == "IDENTIFIER"
            and following.token_type.name == "L_PAREN"
        ):
            return (
                "QUOTED_CALL_OR_IDENTIFIER_LIST_NOT_SUPPORTED",
            )

    return ()


def resolve_numeric_value(node, parameters):
    """Resolve bounded numeric literals and bound parameters.

    Arbitrary SQL expressions are deliberately not evaluated.
    """

    if node is None:
        return None

    while isinstance(node, exp.Paren):
        node = node.this

    negative = isinstance(node, exp.Neg)

    if negative:
        node = node.this

    try:

        if isinstance(node, exp.Parameter):

            index_node = node.this

            if not isinstance(index_node, exp.Literal):
                return None

            if index_node.is_string or not index_node.is_int:
                return None

            index = int(index_node.this)

            if not 1 <= index <= len(parameters):
                return None

            value = parameters[index - 1]

            if type(value) not in (int, float):
                return None

            number = Decimal(str(value))

        elif isinstance(node, exp.Literal):

            if node.is_string:
                return None

            number = Decimal(node.this)

        else:
            return None

        if not number.is_finite():
            return None

        return number.copy_negate() if negative else number

    except (
        InvalidOperation,
        ValueError,
        TypeError,
        OverflowError,
    ):
        return None


def validate_parameter_payload(
    query: CompiledQuery,
    policy: SQLPolicy,
) -> tuple[str, ...]:

    errors = []
    total_bytes = 0

    for value in query.parameters:

        if value is None:
            size = 0

        elif type(value) is bool:
            size = 1

        elif type(value) is int:

            # Conservative signed BIGINT binding range.
            if not -(2 ** 63) <= value <= 2 ** 63 - 1:
                errors.append(
                    "INTEGER_PARAMETER_OUT_OF_RANGE"
                )

            size = 8

        elif type(value) is float:

            if not isfinite(value):
                errors.append(
                    "INVALID_NUMERIC_PARAMETER"
                )

            size = 8

        elif type(value) is str:

            if "\x00" in value:
                errors.append(
                    "INVALID_PARAMETER_STRING"
                )

            try:
                size = len(value.encode("utf-8"))

            except UnicodeError:
                errors.append(
                    "INVALID_PARAMETER_ENCODING"
                )
                continue

        else:
            errors.append(
                "UNSUPPORTED_PARAMETER_TYPE"
            )
            continue

        if size > policy.max_parameter_bytes:
            errors.append(
                "PARAMETER_SIZE_EXCEEDED"
            )

        total_bytes += size

    if total_bytes > policy.max_total_parameter_bytes:
        errors.append(
            "TOTAL_PARAMETER_SIZE_EXCEEDED"
        )

    return tuple(dict.fromkeys(errors))


def validate_power_expressions(
    ast: exp.Expr,
    query: CompiledQuery,
    policy: SQLPolicy,
) -> tuple[str, ...]:

    errors = []

    for power in ast.find_all(exp.Pow):

        exponent = resolve_numeric_value(
            power.expression,
            query.parameters,
        )

        if exponent is None:
            errors.append(
                "POWER_EXPONENT_NOT_STATICALLY_BOUNDED"
            )
            continue

        maximum = Decimal(policy.max_power_exponent)

        if exponent > maximum or exponent < -maximum:
            errors.append(
                "POWER_EXPONENT_LIMIT_EXCEEDED"
            )

    return tuple(dict.fromkeys(errors))


def validate_window_frames(
    ast: exp.Expr,
    query: CompiledQuery,
    policy: SQLPolicy,
) -> tuple[str, ...]:

    errors = []

    for spec in ast.find_all(exp.WindowSpec):

        kind = str(
            spec.args.get("kind") or ""
        ).upper()

        if kind not in {"ROWS", "RANGE", "GROUPS"}:
            errors.append(
                "UNSUPPORTED_WINDOW_FRAME_KIND"
            )

        if spec.args.get("exclude") is not None:
            errors.append(
                "WINDOW_EXCLUSION_NOT_SUPPORTED"
            )

        for key, value in spec.args.items():

            if value and key not in {
                "kind",
                "start",
                "start_side",
                "end",
                "end_side",
                "exclude",
            }:
                errors.append(
                    "UNSUPPORTED_WINDOW_FRAME_OPTION"
                )

        for boundary in ("start", "end"):

            value = spec.args.get(boundary)

            if value is None:
                continue

            side = spec.args.get(
                boundary + "_side"
            )

            if side not in {
                None,
                "PRECEDING",
                "FOLLOWING",
            }:
                errors.append(
                    "UNSUPPORTED_WINDOW_BOUNDARY"
                )

            if isinstance(value, str):

                if value.upper() not in {
                    "UNBOUNDED",
                    "CURRENT ROW",
                }:
                    errors.append(
                        "UNSUPPORTED_WINDOW_BOUNDARY"
                    )

                continue

            offset = resolve_numeric_value(
                value,
                query.parameters,
            )

            if offset is None:
                errors.append(
                    "WINDOW_OFFSET_NOT_STATICALLY_BOUNDED"
                )
                continue

            if (
                offset < 0
                or offset > policy.max_window_offset
            ):
                errors.append(
                    "WINDOW_OFFSET_LIMIT_EXCEEDED"
                )
                continue

            if offset != offset.to_integral_value():
                errors.append(
                    "WINDOW_OFFSET_INTEGER_REQUIRED"
                )

    return tuple(dict.fromkeys(errors))


def validate_expression_security(
    ast: exp.Expr,
    query: CompiledQuery,
    policy: SQLPolicy,
) -> tuple[str, ...]:

    errors = []

    errors.extend(
        validate_power_expressions(
            ast,
            query,
            policy,
        )
    )

    errors.extend(
        validate_window_frames(
            ast,
            query,
            policy,
        )
    )

    # Floating-point equality is not sufficient for
    # proving mandatory authorization predicates.
    for constraint in policy.required_scope:

        if type(constraint.value) is float:
            errors.append(
                "FLOAT_SCOPE_CONSTRAINT_NOT_SUPPORTED"
            )

    return tuple(dict.fromkeys(errors))
