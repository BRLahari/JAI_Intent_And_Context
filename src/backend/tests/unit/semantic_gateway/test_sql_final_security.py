"""Final adversarial regression tests for Stage 3."""

import unittest

from langflow.semantic_gateway.contracts import CompiledQuery
from langflow.semantic_gateway.sql_policy import SQLPolicy
from langflow.semantic_gateway.sql_validator import validate_sql

from test_sql_complex import POLICY


class TestFinalSecurity(unittest.TestCase):

    def check(
        self,
        sql,
        expected,
        error=None,
        parameters=(),
        **overrides,
    ):

        policy = SQLPolicy.model_validate({
            **POLICY.model_dump(),
            **overrides,
        })

        query = CompiledQuery(
            trace_id="final-security-test",
            sql=sql,
            parameters=parameters,
        )

        result = validate_sql(query, policy)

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
            self.assertTrue(
                any(
                    item.startswith(error)
                    for item in result.errors
                ),
                str(result.errors),
            )

    def test_01_quoted_cast(self):
        self.check(
            'SELECT quantity::"INTEGER" FROM sales.orders LIMIT 100',
            False,
            "QUOTED_CAST_TYPE_NOT_SUPPORTED",
        )

    def test_02_quoted_lowercase_cast(self):
        self.check(
            'SELECT quantity::"integer" FROM sales.orders LIMIT 100',
            False,
            "QUOTED_CAST_TYPE_NOT_SUPPORTED",
        )

    def test_03_quoted_cast_function(self):
        self.check(
            'SELECT CAST(quantity AS "INTEGER") FROM sales.orders LIMIT 100',
            False,
            "QUOTED_CAST_TYPE_NOT_SUPPORTED",
        )

    def test_04_normal_cast(self):
        self.check(
            "SELECT quantity::integer FROM sales.orders LIMIT 100",
            True,
        )

    def test_05_quoted_output_alias(self):
        self.check(
            'SELECT quantity AS "INTEGER" FROM sales.orders LIMIT 100',
            True,
        )

    def test_06_inheritance_star(self):
        self.check(
            "SELECT quantity FROM sales.orders * LIMIT 100",
            False,
            "UNREPRESENTED_STAR_SYNTAX",
        )

    def test_07_quoted_inheritance_star(self):
        self.check(
            'SELECT quantity FROM "sales"."orders" * LIMIT 100',
            False,
            "UNREPRESENTED_STAR_SYNTAX",
        )

    def test_08_normal_multiplication(self):
        self.check(
            "SELECT quantity * 2 FROM sales.orders LIMIT 100",
            True,
        )

    def test_09_count_star(self):
        self.check(
            "SELECT COUNT(*) FROM sales.orders LIMIT 100",
            True,
        )

    def test_10_group_alias_collision(self):
        self.check("""
            SELECT o.product_id AS quantity,
                   SUM(o.quantity)
            FROM sales.orders o
            GROUP BY quantity
            LIMIT 100
        """, False,
            "AMBIGUOUS_GROUP_OUTPUT_ALIAS",
        )

    def test_11_qualified_group(self):
        self.check("""
            SELECT o.product_id AS quantity,
                   SUM(o.quantity)
            FROM sales.orders o
            GROUP BY o.product_id
            LIMIT 100
        """, True)

    def test_12_duplicate_derived_output(self):
        self.check("""
            SELECT x.quantity
            FROM (
                SELECT quantity,
                       product_id AS quantity
                FROM sales.orders
            ) x
            LIMIT 100
        """, False,
            "AMBIGUOUS_DERIVED_OUTPUT",
        )

    def test_13_duplicate_cte_output(self):
        self.check("""
            WITH x AS (
                SELECT quantity,
                       product_id AS quantity
                FROM sales.orders
            )
            SELECT x.quantity
            FROM x
            LIMIT 100
        """, False,
            "AMBIGUOUS_DERIVED_OUTPUT",
        )

    def test_14_valid_derived_output(self):
        self.check("""
            SELECT x.quantity
            FROM (
                SELECT quantity,
                       product_id
                FROM sales.orders
            ) x
            LIMIT 100
        """, True)

    def test_15_large_lag_offset(self):
        self.check("""
            SELECT LAG(quantity, 100000000)
            OVER (ORDER BY product_id)
            FROM sales.orders
            LIMIT 100
        """, False,
            "NAVIGATION_OFFSET_LIMIT_EXCEEDED",
        )

    def test_16_large_lead_offset(self):
        self.check("""
            SELECT LEAD(quantity, 100000000)
            OVER (ORDER BY product_id)
            FROM sales.orders
            LIMIT 100
        """, False,
            "NAVIGATION_OFFSET_LIMIT_EXCEEDED",
        )

    def test_17_valid_lag_offset(self):
        self.check("""
            SELECT LAG(quantity, 2)
            OVER (ORDER BY product_id)
            FROM sales.orders
            LIMIT 100
        """, True)

    def test_18_default_lag_offset(self):
        self.check("""
            SELECT LAG(quantity)
            OVER (ORDER BY product_id)
            FROM sales.orders
            LIMIT 100
        """, True)

    def test_19_parameterised_offset(self):
        self.check("""
            SELECT LAG(quantity, $1)
            OVER (ORDER BY product_id)
            FROM sales.orders
            LIMIT 100
        """, True,
            parameters=(2,),
        )

    def test_20_large_parameterised_offset(self):
        self.check("""
            SELECT LAG(quantity, $1)
            OVER (ORDER BY product_id)
            FROM sales.orders
            LIMIT 100
        """, False,
            "NAVIGATION_OFFSET_LIMIT_EXCEEDED",
            parameters=(100000000,),
        )

    def test_21_dynamic_offset(self):
        self.check("""
            SELECT LAG(quantity, product_id)
            OVER (ORDER BY product_id)
            FROM sales.orders
            LIMIT 100
        """, False,
            "NAVIGATION_OFFSET_NOT_STATICALLY_BOUNDED",
        )

    def test_22_fractional_offset(self):
        self.check("""
            SELECT LAG(quantity, 1.5)
            OVER (ORDER BY product_id)
            FROM sales.orders
            LIMIT 100
        """, False,
            "NAVIGATION_OFFSET_INTEGER_REQUIRED",
        )

    def test_23_large_numeric_exponent(self):
        self.check(
            "SELECT 1e100000000 FROM sales.orders LIMIT 100",
            False,
            "NUMERIC_LITERAL_EXPONENT_EXCEEDED",
        )

    def test_24_large_negative_exponent(self):
        self.check(
            "SELECT 1e-100000000 FROM sales.orders LIMIT 100",
            False,
            "NUMERIC_LITERAL_EXPONENT_EXCEEDED",
        )

    def test_25_large_numeric_literal(self):

        number = "9" * 300

        self.check(
            f"SELECT {number} FROM sales.orders LIMIT 100",
            False,
            "NUMERIC_LITERAL_LENGTH_EXCEEDED",
        )

    def test_26_normal_decimal(self):
        self.check(
            "SELECT 0.0000125 FROM sales.orders LIMIT 100",
            True,
        )

    def test_27_normal_scientific_notation(self):
        self.check(
            "SELECT 1e5 FROM sales.orders LIMIT 100",
            True,
        )

    def test_28_unverified_database_scope(self):
        self.check(
            "SELECT quantity FROM sales.orders LIMIT 100",
            False,
            "DATABASE_SCOPE_VERIFICATION_REQUIRED",
            scope_mode="database_enforced",
        )

    def test_29_unverified_complex_database_scope(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            JOIN sales.products p
                ON o.product_id = p.product_id
            LIMIT 100
        """, False,
            "DATABASE_SCOPE_VERIFICATION_REQUIRED",
            scope_mode="database_enforced",
        )

    def test_30_alias_shadowing(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE EXISTS (
                SELECT 1
                FROM sales.products o
                WHERE o.quantity > 0
            )
            LIMIT 100
        """, False,
            "COLUMN_NOT_ALLOWED",
        )

    def test_31_token_limit(self):
        self.check(
            "SELECT quantity FROM sales.orders LIMIT 100",
            False,
            "SQL_TOKEN_LIMIT_EXCEEDED",
            max_sql_tokens=5,
        )

    def test_32_custom_offset_limit(self):
        self.check("""
            SELECT LEAD(quantity, 11)
            OVER (ORDER BY product_id)
            FROM sales.orders
            LIMIT 100
        """, False,
            "NAVIGATION_OFFSET_LIMIT_EXCEEDED",
            max_window_offset=10,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
