"""Extended analytical function tests for JAI Stage 3."""

import unittest

from langflow.semantic_gateway.contracts import CompiledQuery
from langflow.semantic_gateway.sql_policy import SQLPolicy, TablePolicy
from langflow.semantic_gateway.sql_validator import validate_sql


POLICY = SQLPolicy(
    policy_id="function-regression",
    tenant_id="test-tenant",
    scope_mode="unrestricted_approved",
    allowed_tables=(
        TablePolicy(
            schema_name="sales",
            table_name="analytics",
            allowed_columns=frozenset({
                "product_id",
                "product_name",
                "quantity",
                "report_month",
                "tenant_id",
            }),
        ),
    ),
)


VALID_EXPRESSIONS = {
    # Date and time
    "date_trunc": "DATE_TRUNC('month', report_month)",
    "extract_year": "EXTRACT(YEAR FROM report_month)",
    "extract_month": "EXTRACT(MONTH FROM report_month)",
    "date_part": "DATE_PART('year', report_month)",
    "current_date": "CURRENT_DATE",
    "current_timestamp": "CURRENT_TIMESTAMP",
    "interval": "report_month + INTERVAL '1 month'",
    "to_char": "TO_CHAR(report_month, 'YYYY-MM')",
    "to_date": "TO_DATE('2025-07-01', 'YYYY-MM-DD')",

    # String operations
    "lower": "LOWER(product_name)",
    "upper": "UPPER(product_name)",
    "trim": "TRIM(product_name)",
    "ltrim": "LTRIM(product_name)",
    "rtrim": "RTRIM(product_name)",
    "length": "LENGTH(product_name)",
    "substring": "SUBSTRING(product_name FROM 1 FOR 5)",
    "concat": "CONCAT(product_name, '-test')",
    "replace": "REPLACE(product_name, 'a', 'b')",
    "left": "LEFT(product_name, 3)",
    "right": "RIGHT(product_name, 3)",
    "split_part": "SPLIT_PART(product_name, '-', 1)",
    "concatenation": "product_name || '-test'",

    # Mathematics
    "round": "ROUND(quantity, 2)",
    "ceil": "CEIL(quantity)",
    "floor": "FLOOR(quantity)",
    "power": "POWER(quantity, 2)",
    "sqrt": "SQRT(quantity)",
    "abs": "ABS(quantity)",
    "mod": "MOD(quantity, 2)",
    "ln": "LN(quantity)",
    "log": "LOG(10, quantity)",
    "exp": "EXP(quantity)",
    "greatest": "GREATEST(quantity, 0)",
    "least": "LEAST(quantity, 100)",

    # Aggregation
    "count_distinct": "COUNT(DISTINCT product_id)",
    "string_agg": "STRING_AGG(product_name, ',')",
    "array_agg": "ARRAY_AGG(product_id)",
    "bool_and": "BOOL_AND(quantity > 0)",
    "bool_or": "BOOL_OR(quantity > 0)",
    "percentile_disc": (
        "PERCENTILE_DISC(0.5) "
        "WITHIN GROUP (ORDER BY quantity)"
    ),
    "corr": "CORR(quantity, product_id)",
    "covar_pop": "COVAR_POP(quantity, product_id)",
    "covar_samp": "COVAR_SAMP(quantity, product_id)",

    # Conditional expressions
    "coalesce": "COALESCE(quantity, 0)",
    "nullif": "NULLIF(quantity, 0)",
    "distinct_from": "quantity IS DISTINCT FROM 0",
    "not_distinct_from": "quantity IS NOT DISTINCT FROM 0",
    "ilike": "product_name ILIKE '%test%'",
    "like": "product_name LIKE '%test%'",
}


INVALID_EXPRESSIONS = {
    "unauthorized_lower": "LOWER(secret_column)",
    "unauthorized_extract": "EXTRACT(YEAR FROM secret_date)",
    "unauthorized_aggregation": "ARRAY_AGG(secret_column)",
    "unauthorized_string_agg": "STRING_AGG(secret_column, ',')",
    "unauthorized_math": "POWER(secret_column, 2)",
    "unsafe_nested_function": "ABS(pg_sleep(10))",
    "unsafe_concat_function": "CONCAT(product_name, current_setting('server_version'))",
    "read_server_file": "pg_read_file('/etc/passwd')",
    "change_configuration": "set_config('search_path', 'public', false)",
    "unknown_function": "unknown_function(quantity)",
    "anonymous_age_blocked": "AGE(CURRENT_DATE, report_month)",
    "unsafe_aggregate_argument": "ARRAY_AGG(pg_sleep(1))",
    "sequence_mutation": "nextval('test_sequence')",
}


class TestExtendedFunctions(unittest.TestCase):

    def check_expression(
        self,
        expression,
        expected,
        policy=POLICY,
    ):

        sql = (
            f"SELECT {expression} "
            "FROM sales.analytics LIMIT 100"
        )

        result = validate_sql(
            CompiledQuery(
                trace_id="function-test",
                sql=sql,
            ),
            policy,
        )

        print(
            expression,
            "=>",
            result.model_dump(),
            flush=True,
        )

        self.assertEqual(
            result.passed,
            expected,
            str(result.errors),
        )

        self.assertNotIn(
            "INTERNAL_SQL_VALIDATION_ERROR",
            result.errors,
        )

    def test_policy_can_disable_function(self):

        restricted = POLICY.model_copy(
            update={
                "allowed_functions":
                    POLICY.allowed_functions - {"LOWER"}
            }
        )

        self.check_expression(
            "LOWER(product_name)",
            False,
            restricted,
        )


def make_test(expression, expected):

    def test(self):
        self.check_expression(expression, expected)

    return test


for name, expression in VALID_EXPRESSIONS.items():

    setattr(
        TestExtendedFunctions,
        f"test_valid_{name}",
        make_test(expression, True),
    )


for name, expression in INVALID_EXPRESSIONS.items():

    setattr(
        TestExtendedFunctions,
        f"test_invalid_{name}",
        make_test(expression, False),
    )


if __name__ == "__main__":
    unittest.main(verbosity=2)
