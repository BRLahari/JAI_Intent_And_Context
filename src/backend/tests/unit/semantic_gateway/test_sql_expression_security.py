"""Expression and parameter security regression tests."""

import unittest

from langflow.semantic_gateway.contracts import CompiledQuery
from langflow.semantic_gateway.sql_validator import validate_sql
from langflow.semantic_gateway.sql_policy import SQLPolicy

from test_sql_complex import POLICY


class TestExpressionSecurity(unittest.TestCase):

    def check(
        self,
        expression,
        expected,
        parameters=(),
        policy=POLICY,
        error=None,
    ):

        sql = f"""
            SELECT {expression}
            FROM sales.orders o
            LIMIT 100
        """

        result = validate_sql(
            CompiledQuery(
                trace_id="expression-security-test",
                sql=sql,
                parameters=parameters,
            ),
            policy,
        )

        print(
            self._testMethodName,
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

        if error:
            self.assertIn(error, result.errors)

    def test_01_standard_sum(self):
        self.check("SUM(o.quantity)", True)

    def test_02_lowercase_sum(self):
        self.check("sum(o.quantity)", True)

    def test_03_quoted_upper_function(self):
        self.check('"SUM"(o.quantity)', False)

    def test_04_quoted_lower_function(self):
        self.check('"sum"(o.quantity)', False)

    def test_05_quoted_function_comment(self):
        self.check(
            '"SUM" /* comment */ (o.quantity)',
            False,
        )

    def test_06_quoted_column(self):
        self.check('o."quantity"', True)

    def test_07_quoted_alias(self):
        self.check('o.quantity AS "SUM"', True)

    def test_08_string_literal(self):
        self.check(
            """' "SUM"(quantity) '""",
            True,
        )

    def test_09_qualified_function(self):
        self.check(
            "pg_catalog.sum(o.quantity)",
            False,
        )

    def test_10_custom_function(self):
        self.check(
            "custom.sum(o.quantity)",
            False,
        )

    def test_11_power_literal(self):
        self.check(
            "POWER(o.quantity, 2)",
            True,
        )

    def test_12_power_negative(self):
        self.check(
            "POWER(o.quantity, -2)",
            True,
        )

    def test_13_power_boundary(self):
        self.check(
            "POWER(o.quantity, 1000)",
            True,
        )

    def test_14_power_large(self):
        self.check(
            "POWER(o.quantity, 1001)",
            False,
            error="POWER_EXPONENT_LIMIT_EXCEEDED",
        )

    def test_15_power_large_negative(self):
        self.check(
            "POWER(o.quantity, -1001)",
            False,
        )

    def test_16_power_parameter(self):
        self.check(
            "POWER(o.quantity, $1)",
            True,
            (2,),
        )

    def test_17_power_large_parameter(self):
        self.check(
            "POWER(o.quantity, $1)",
            False,
            (100000000,),
        )

    def test_18_power_string_parameter(self):
        self.check(
            "POWER(o.quantity, $1)",
            False,
            ("2",),
        )

    def test_19_power_boolean_parameter(self):
        self.check(
            "POWER(o.quantity, $1)",
            False,
            (True,),
        )

    def test_20_power_dynamic_expression(self):
        self.check(
            "POWER(o.quantity, 10 * 20)",
            False,
        )

    def test_21_power_dynamic_column(self):
        self.check(
            "POWER(o.quantity, o.product_id)",
            False,
        )

    def test_22_power_operator(self):
        self.check(
            "o.quantity ^ 2",
            True,
        )

    def test_23_power_operator_large(self):
        self.check(
            "o.quantity ^ 100000000",
            False,
        )

    def test_24_window_standard(self):
        self.check("""
            SUM(o.quantity) OVER (
                ORDER BY o.product_id
                ROWS BETWEEN 2 PRECEDING
                AND CURRENT ROW
            )
        """, True)

    def test_25_window_large(self):
        self.check("""
            SUM(o.quantity) OVER (
                ORDER BY o.product_id
                ROWS BETWEEN 100000000 PRECEDING
                AND CURRENT ROW
            )
        """, False,
            error="WINDOW_OFFSET_LIMIT_EXCEEDED")

    def test_26_window_boundary(self):
        self.check("""
            SUM(o.quantity) OVER (
                ORDER BY o.product_id
                ROWS BETWEEN 10000 PRECEDING
                AND CURRENT ROW
            )
        """, True)

    def test_27_window_parameter(self):
        self.check("""
            SUM(o.quantity) OVER (
                ORDER BY o.product_id
                ROWS BETWEEN $1 PRECEDING
                AND CURRENT ROW
            )
        """, True, (10,))

    def test_28_window_large_parameter(self):
        self.check("""
            SUM(o.quantity) OVER (
                ORDER BY o.product_id
                ROWS BETWEEN $1 PRECEDING
                AND CURRENT ROW
            )
        """, False, (10001,))

    def test_29_window_negative_parameter(self):
        self.check("""
            SUM(o.quantity) OVER (
                ORDER BY o.product_id
                ROWS BETWEEN $1 PRECEDING
                AND CURRENT ROW
            )
        """, False, (-1,))

    def test_30_window_fractional_parameter(self):
        self.check("""
            SUM(o.quantity) OVER (
                ORDER BY o.product_id
                ROWS BETWEEN $1 PRECEDING
                AND CURRENT ROW
            )
        """, False, (1.5,))

    def test_31_window_unbounded(self):
        self.check("""
            SUM(o.quantity) OVER (
                ORDER BY o.product_id
                ROWS BETWEEN UNBOUNDED PRECEDING
                AND CURRENT ROW
            )
        """, True)

    def test_32_window_exclusion(self):
        self.check("""
            SUM(o.quantity) OVER (
                ORDER BY o.product_id
                ROWS BETWEEN 2 PRECEDING
                AND CURRENT ROW
                EXCLUDE CURRENT ROW
            )
        """, False)

    def test_33_parameter_size_boundary(self):
        self.check(
            "$1",
            True,
            ("a" * 65536,),
        )

    def test_34_parameter_size_exceeded(self):
        self.check(
            "$1",
            False,
            ("a" * 65537,),
            error="PARAMETER_SIZE_EXCEEDED",
        )

    def test_35_parameter_null_byte(self):
        self.check(
            "$1",
            False,
            ("abc\x00def",),
            error="INVALID_PARAMETER_STRING",
        )

    def test_36_integer_parameter_boundary(self):
        self.check(
            "$1",
            True,
            (2**63 - 1,),
        )

    def test_37_integer_parameter_overflow(self):
        self.check(
            "$1",
            False,
            (2**63,),
            error="INTEGER_PARAMETER_OUT_OF_RANGE",
        )

    def test_38_total_parameter_size(self):

        policy = SQLPolicy.model_validate({
            **POLICY.model_dump(),
            "max_parameter_bytes": 100,
            "max_total_parameter_bytes": 150,
        })

        self.check(
            "CONCAT($1, $2)",
            False,
            ("a" * 100, "b" * 100),
            policy,
            error="TOTAL_PARAMETER_SIZE_EXCEEDED",
        )

    def test_39_custom_power_limit(self):

        policy = SQLPolicy.model_validate({
            **POLICY.model_dump(),
            "max_power_exponent": 10,
        })

        self.check(
            "POWER(o.quantity, 11)",
            False,
            policy=policy,
        )

    def test_40_custom_window_limit(self):

        policy = SQLPolicy.model_validate({
            **POLICY.model_dump(),
            "max_window_offset": 5,
        })

        self.check("""
            SUM(o.quantity) OVER (
                ORDER BY o.product_id
                ROWS BETWEEN 6 PRECEDING
                AND CURRENT ROW
            )
        """, False, policy=policy)


if __name__ == "__main__":
    unittest.main(verbosity=2)
