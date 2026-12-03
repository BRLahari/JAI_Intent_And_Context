"""Original AST column-resolution security tests."""

import unittest

from langflow.semantic_gateway.contracts import CompiledQuery
from langflow.semantic_gateway.sql_validator import validate_sql

from test_sql_complex import POLICY


class TestColumnSecurity(unittest.TestCase):

    def check(self, sql, expected, error_code=None):

        result = validate_sql(
            CompiledQuery(
                trace_id="column-security-test",
                sql=sql,
            ),
            POLICY,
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

        if error_code:
            self.assertTrue(
                any(
                    error.startswith(error_code)
                    for error in result.errors
                ),
                str(result.errors),
            )

    def test_01_unqualified_join_column(self):
        self.check("""
            SELECT quantity
            FROM sales.orders o
            JOIN sales.products p
            ON o.product_id = p.product_id
            LIMIT 100
        """, False,
            "EXPLICIT_COLUMN_QUALIFICATION_REQUIRED")

    def test_02_qualified_join_column(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            JOIN sales.products p
            ON o.product_id = p.product_id
            LIMIT 100
        """, True)

    def test_03_single_table_column(self):
        self.check("""
            SELECT quantity
            FROM sales.orders
            LIMIT 100
        """, True)

    def test_04_order_by_output_alias(self):
        self.check("""
            SELECT o.quantity AS total_quantity
            FROM sales.orders o
            JOIN sales.products p
            ON o.product_id = p.product_id
            ORDER BY total_quantity
            LIMIT 100
        """, True)

    def test_05_unqualified_subquery_column(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE o.quantity > (
                SELECT AVG(quantity)
                FROM sales.orders x
                WHERE x.product_id = o.product_id
            )
            LIMIT 100
        """, False,
            "SUBQUERY_COLUMN_QUALIFICATION_REQUIRED")

    def test_06_qualified_correlation(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE o.quantity > (
                SELECT AVG(x.quantity)
                FROM sales.orders x
                WHERE x.product_id = o.product_id
            )
            LIMIT 100
        """, True)

    def test_07_cte_output(self):
        self.check("""
            WITH result AS (
                SELECT o.quantity
                FROM sales.orders o
            )
            SELECT quantity
            FROM result
            LIMIT 100
        """, True)

    def test_08_group_by_alias(self):
        self.check("""
            SELECT o.product_id AS product,
                   SUM(o.quantity) AS total
            FROM sales.orders o
            JOIN sales.products p
            ON o.product_id = p.product_id
            GROUP BY product
            ORDER BY total
            LIMIT 100
        """, False,
            "AMBIGUOUS_GROUP_OUTPUT_ALIAS")

    def test_09_qualified_group_by(self):
        self.check("""
            SELECT o.product_id AS product,
                   SUM(o.quantity) AS total
            FROM sales.orders o
            JOIN sales.products p
            ON o.product_id = p.product_id
            GROUP BY o.product_id
            ORDER BY total
            LIMIT 100
        """, True)

    def test_10_group_by_ordinal(self):
        self.check("""
            SELECT o.product_id AS product,
                   SUM(o.quantity) AS total
            FROM sales.orders o
            JOIN sales.products p
            ON o.product_id = p.product_id
            GROUP BY 1
            ORDER BY total
            LIMIT 100
        """, True)

    def test_11_unqualified_where_column(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            JOIN sales.products p
            ON o.product_id = p.product_id
            WHERE quantity > 10
            LIMIT 100
        """, False)

    def test_12_unqualified_aggregate_column(self):
        self.check("""
            SELECT SUM(quantity)
            FROM sales.orders o
            JOIN sales.products p
            ON o.product_id = p.product_id
            LIMIT 100
        """, False)

    def test_13_unqualified_join_condition(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            JOIN sales.products p
            ON quantity > 10
            LIMIT 100
        """, False)

    def test_14_ambiguous_output_alias(self):
        self.check("""
            SELECT o.quantity AS result,
                   o.product_id AS result
            FROM sales.orders o
            JOIN sales.products p
            ON o.product_id = p.product_id
            ORDER BY result
            LIMIT 100
        """, False,
            "AMBIGUOUS_OUTPUT_ALIAS")

    def test_15_unauthorized_order_expression(self):
        self.check("""
            SELECT o.quantity AS result
            FROM sales.orders o
            JOIN sales.products p
            ON o.product_id = p.product_id
            ORDER BY p.secret_column
            LIMIT 100
        """, False)

    def test_16_unqualified_nested_exists(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE product_id = o.product_id
            )
            LIMIT 100
        """, False)

    def test_17_qualified_nested_exists(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE p.product_id = o.product_id
            )
            LIMIT 100
        """, True)

    def test_18_order_by_alias_expression(self):
        self.check("""
            SELECT o.quantity AS result
            FROM sales.orders o
            JOIN sales.products p
            ON o.product_id = p.product_id
            ORDER BY result + 1
            LIMIT 100
        """, False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
