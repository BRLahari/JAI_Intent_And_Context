"""Stage 3: deterministic PostgreSQL SQL validation for JAI."""

from math import isfinite

import sqlglot
from sqlglot import exp
from sqlglot.errors import ErrorLevel

from .contracts import CompiledQuery, ValidationOutcome
from .sql_identifiers import validate_identifiers
from .sql_final_security import validate_final_security
from .sql_resource_security import (
    validate_sql_payload,
    validate_ast_resources,
)
from .sql_policy import SQLPolicy, ScopeConstraint
from .sql_complex import (
    COMPLEX_NODES,
    validate_complex_structure,
)



# Explicitly supported AST structures for the initial MVP.
# New structures require review and regression tests.
ALLOWED_NODES = frozenset({
    "ArrayAgg",
    "Ceil",
    "Concat",
    "Corr",
    "CovarPop",
    "CovarSamp",
    "CurrentDate",
    "CurrentTimestamp",
    "DPipe",
    "Exp",
    "Extract",
    "Floor",
    "Greatest",
    "GroupConcat",
    "Interval",
    "Least",
    "Left",
    "Length",
    "Ln",
    "Log",
    "LogicalAnd",
    "LogicalOr",
    "Lower",
    "NullSafeEQ",
    "NullSafeNEQ",
    "PercentileDisc",
    "Pow",
    "Replace",
    "Right",
    "SplitPart",
    "Sqrt",
    "StrToDate",
    "Substring",
    "TimeToStr",
    "Trim",
    "Upper",

    # Advanced analytical SQL structures
    "Window",
    "WindowSpec",
    "RowNumber",
    "Rank",
    "DenseRank",
    "Lag",
    "Lead",
    "PercentileCont",
    "WithinGroup",
    "Filter",
    "Stddev",
    "StddevPop",
    "Variance",
    "VariancePop",

    "Select", "From", "Table", "TableAlias",
    "Identifier", "Column", "Alias", "Literal",
    "Null", "Boolean", "Paren", "Where",
    "Group", "Order", "Ordered", "Limit",
    "Having", "Distinct",
    "And", "Or", "Not",
    "EQ", "NEQ", "GT", "GTE", "LT", "LTE",
    "Is", "Between", "In", "Like", "ILike",
    "Add", "Sub", "Mul", "Div", "Mod", "Neg",
    "Case", "If", "Cast", "DataType",
    "DataTypeParam", "Parameter",
    "AtTimeZone", "TimestampTrunc", "DateTrunc",
    "Var", "Sum", "Count", "Avg", "Min", "Max",
    "Round", "Abs", "Coalesce", "Nullif",
    "Star",
})

STRUCTURAL_FUNCTIONS = frozenset({"Exists",
    "And", "Or", "Not", "Case", "If", "Cast",
})

COMPARISONS = {
    "=": exp.EQ,
    ">=": exp.GTE,
    "<=": exp.LTE,
    ">": exp.GT,
    "<": exp.LT,
}


def _reject(*errors: str) -> ValidationOutcome:
    return ValidationOutcome(
        passed=False,
        errors=tuple(dict.fromkeys(errors)),
    )


def _identifier(node) -> str:
    """Respect PostgreSQL quoted identifier semantics."""
    if not isinstance(node, exp.Identifier):
        return ""

    name = node.name

    if node.args.get("quoted"):
        return name

    return name.lower()


def _unwrap(node):
    while isinstance(node, exp.Paren):
        node = node.this
    return node


def _parameter_index(node):
    value = node.this

    if not isinstance(value, exp.Literal):
        return None

    if value.is_string or not value.is_int:
        return None

    index = int(value.this)
    return index if index > 0 else None


def _scalar_value(node, parameters):
    node = _unwrap(node)

    if isinstance(node, exp.Parameter):
        index = _parameter_index(node)

        if index is None or index > len(parameters):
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
        except (ValueError, TypeError):
            return False, None

    return False, None


def _conjuncts(node):
    """Extract only mandatory top-level AND predicates.

    Conditions inside OR, CASE, NOT or other expressions
    cannot independently establish mandatory scope.
    """
    node = _unwrap(node)

    if isinstance(node, exp.And):
        yield from _conjuncts(node.this)
        yield from _conjuncts(node.expression)
    else:
        yield node


def _scope_matches(
    predicate,
    constraint: ScopeConstraint,
    table_alias: str,
    parameters,
) -> bool:

    expected = COMPARISONS[constraint.operator]

    if not isinstance(predicate, expected):
        return False

    column = _unwrap(predicate.this)

    if not isinstance(column, exp.Column):
        return False

    if _identifier(column.this) != constraint.column_name:
        return False

    qualifier = _identifier(column.args.get("table"))

    if qualifier and qualifier != table_alias:
        return False

    valid, value = _scalar_value(
        predicate.expression,
        parameters,
    )

    if not valid:
        return False

    # Prevent Python's True == 1 equivalence.
    return (
        type(value) is type(constraint.value)
        and value == constraint.value
    )



from .sql_expression_security import (
    validate_token_security,
    validate_parameter_payload,
    validate_expression_security,
)

def _validate(
    query: CompiledQuery,
    policy: SQLPolicy,
) -> ValidationOutcome:

    errors = []

    if query.dialect != policy.dialect:
        return _reject("SQL_DIALECT_NOT_ALLOWED")

    if policy.scope_mode == "database_enforced":
        return _reject(
            "DATABASE_SCOPE_VERIFICATION_REQUIRED"
        )

    sql_errors = validate_sql_payload(
        query.sql,
        policy,
    )

    if sql_errors:
        return _reject(*sql_errors)

    if len(query.parameters) > policy.max_parameters:
        return _reject("PARAMETER_LIMIT_EXCEEDED")

    for value in query.parameters:
        if isinstance(value, float) and not isfinite(value):
            return _reject("INVALID_NUMERIC_PARAMETER")


    payload_errors = validate_parameter_payload(
        query,
        policy,
    )

    if payload_errors:
        return _reject(*payload_errors)

    token_errors = validate_token_security(
        query.sql,
    )

    if token_errors:
        return _reject(*token_errors)

    try:
        statements = sqlglot.parse(
            query.sql,
            read="postgres",
            error_level=ErrorLevel.RAISE,
        )
    except Exception:
        return _reject("SQL_PARSE_ERROR")

    if len(statements) != 1 or statements[0] is None:
        return _reject("EXACTLY_ONE_STATEMENT_REQUIRED")

    ast = statements[0]

    if not isinstance(
        ast,
        (exp.Select, exp.Union,
         exp.Intersect, exp.Except),
    ):
        return _reject("ONLY_SELECT_ALLOWED")

    resource_errors = validate_ast_resources(
        ast,
        policy,
    )

    if resource_errors:
        return _reject(*resource_errors)

    nodes = list(ast.walk())

    # Enforce PostgreSQL identifier security uniformly.
    identifier_errors = validate_identifiers(ast)

    if identifier_errors:
        return _reject(*identifier_errors)




    expression_errors = validate_expression_security(
        ast,
        query,
        policy,
    )

    if expression_errors:
        return _reject(*expression_errors)


    unsupported = sorted({
        type(node).__name__
        for node in nodes
        if type(node).__name__ not in (ALLOWED_NODES | COMPLEX_NODES)
    })

    if unsupported:
        return _reject(
            "UNSUPPORTED_SQL_STRUCTURE: "
            + ", ".join(unsupported)
        )

    final_errors = validate_final_security(
        ast,
        query,
        policy,
    )

    if final_errors:
        return _reject(*final_errors)

    is_complex = (
        any(
            type(node).__name__ in COMPLEX_NODES
            for node in nodes
        )
        or sum(
            isinstance(node, exp.Select)
            for node in nodes
        ) > 1
    )

    if is_complex:
        complex_errors = validate_complex_structure(
            ast, query, policy
        )

        if complex_errors:
            return _reject(*complex_errors)

    else:
        # Restrict MVP to one physical table and one SELECT.
        if sum(isinstance(n, exp.Select) for n in nodes) != 1:
            return _reject("NESTED_SELECT_NOT_SUPPORTED")

        allowed_select_args = {
            "expressions", "from_", "where", "group",
            "having", "order", "limit", "distinct",
        }

        for key, value in ast.args.items():
            if value and key not in allowed_select_args:
                return _reject(
                    f"UNSUPPORTED_SELECT_CLAUSE: {key}"
                )

        tables = list(ast.find_all(exp.Table))

        if len(tables) != 1:
            return _reject("EXACTLY_ONE_PHYSICAL_TABLE_REQUIRED")

        table = tables[0]

        if any(
            value
            for key, value in table.args.items()
            if key not in {"this", "db", "alias"}
        ):
            return _reject("UNSUPPORTED_TABLE_REFERENCE")

        source = ast.args.get("from_")

        if source is None or source.this is not table:
            return _reject("INVALID_TABLE_SOURCE")

        schema_name = _identifier(table.args.get("db"))
        table_name = _identifier(table.this)

        if not schema_name or not table_name:
            return _reject("SCHEMA_QUALIFIED_TABLE_REQUIRED")

        table_policy = policy.get_table_policy(
            schema_name,
            table_name,
        )

        if table_policy is None:
            return _reject(
                f"TABLE_NOT_ALLOWED: {schema_name}.{table_name}"
            )

        alias_node = table.args.get("alias")

        if alias_node is not None:
            if alias_node.args.get("columns"):
                return _reject("TABLE_COLUMN_ALIAS_NOT_SUPPORTED")

            table_alias = _identifier(alias_node.this)
        else:
            table_alias = table_name

        # Column permissions.
        for column in ast.find_all(exp.Column):

            if column.args.get("catalog") or column.args.get("db"):
                errors.append("UNSUPPORTED_COLUMN_QUALIFICATION")
                continue

            qualifier = _identifier(column.args.get("table"))

            if qualifier and qualifier != table_alias:
                errors.append("UNKNOWN_TABLE_QUALIFIER")
                continue

            name = _identifier(column.this)

            if name not in table_policy.allowed_columns:
                errors.append(f"COLUMN_NOT_ALLOWED: {name}")


    # Wildcard projection is prohibited.
    # COUNT(*) is permitted.
    for star in ast.find_all(exp.Star):
        if (
            not isinstance(star.parent, exp.Count)
            or star.parent.this is not star
            or any(star.args.values())
        ):
            errors.append("WILDCARD_NOT_ALLOWED")

    # Function allowlist.
    for function in ast.find_all(exp.Func):

        if type(function).__name__ in STRUCTURAL_FUNCTIONS:
            continue

        name = function.sql_name().upper()

        if name not in policy.allowed_functions:
            errors.append(f"FUNCTION_NOT_ALLOWED: {name}")

    # Cast type allowlist.
    for cast in ast.find_all(exp.Cast):
        target = cast.args.get("to")

        if not isinstance(target, exp.DataType):
            errors.append("INVALID_CAST_TARGET")
            continue

        type_name = target.this.name

        if type_name not in policy.allowed_cast_types:
            errors.append(f"CAST_TYPE_NOT_ALLOWED: {type_name}")

        if target.expressions:
            errors.append("CAST_TYPE_MODIFIER_NOT_SUPPORTED")

    # PostgreSQL positional parameters: $1, $2, ...
    parameter_indices = set()

    for parameter in ast.find_all(exp.Parameter):
        index = _parameter_index(parameter)

        if index is None:
            errors.append("INVALID_PARAMETER_REFERENCE")
        else:
            parameter_indices.add(index)

    expected_indices = set(
        range(1, len(query.parameters) + 1)
    )

    if parameter_indices != expected_indices:
        errors.append("PARAMETER_BINDING_MISMATCH")

    # Enforce a literal output row limit.
    limit = ast.args.get("limit")

    if limit is None:
        errors.append("LIMIT_REQUIRED")
    else:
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

    if not is_complex:
        # Enforce mandatory row-level predicates.
        constraints = [
            constraint
            for constraint in policy.required_scope
            if (
                constraint.schema_name == schema_name
                and constraint.table_name == table_name
            )
        ]

        if policy.scope_mode == "required_predicates":
            if not constraints:
                errors.append("TABLE_SCOPE_POLICY_MISSING")

        if constraints:
            where = ast.args.get("where")

            predicates = (
                list(_conjuncts(where.this))
                if where is not None
                else []
            )

            for constraint in constraints:
                if not any(
                    _scope_matches(
                        predicate,
                        constraint,
                        table_alias,
                        query.parameters,
                    )
                    for predicate in predicates
                ):
                    errors.append(
                        "REQUIRED_SCOPE_MISSING: "
                        + constraint.column_name
                    )


    if errors:
        return _reject(*errors)

    return ValidationOutcome(
        passed=True,
        errors=(),
    )


def validate_sql(
    query: CompiledQuery,
    policy: SQLPolicy,
) -> ValidationOutcome:
    """Validate without executing or rewriting the SQL.

    Policy must originate from trusted JAI application code.
    Unexpected validation failures are rejected.
    """

    try:
        return _validate(query, policy)
    except Exception:
        return _reject("INTERNAL_SQL_VALIDATION_ERROR")
