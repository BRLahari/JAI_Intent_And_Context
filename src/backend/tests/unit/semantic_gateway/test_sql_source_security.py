"""Physical source identity security regression tests."""

import unittest

from langflow.semantic_gateway.contracts import CompiledQuery
from langflow.semantic_gateway.sql_validator import validate_sql

from test_sql_complex import POLICY, SCOPED_POLICY


class TestSourceSecurity(unittest.TestCase):

    def check(
        self,
        sql,
        expected,
        policy=POLICY,
        parameters=(),
    ):

        result = validate_sql(
            CompiledQuery(
                trace_id="source-security-test",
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

    def test_01_mixed_case_cte(self):
        self.check("""
            WITH Result AS (
                SELECT o.quantity
                FROM sales.orders o
            )
            SELECT quantity
            FROM RESULT
            LIMIT 100
        """, True)

    def test_02_quoted_cte(self):
        self.check("""
            WITH "Result" AS (
                SELECT o.quantity
                FROM sales.orders o
            )
            SELECT quantity
            FROM "Result"
            LIMIT 100
        """, True)

    def test_03_quoted_cte_mismatch(self):
        self.check("""
            WITH "Result" AS (
                SELECT o.quantity
                FROM sales.orders o
            )
            SELECT quantity
            FROM result
            LIMIT 100
        """, False)

    def test_04_physical_table_shadowing(self):
        self.check("""
            WITH orders AS (
                SELECT p.product_id
                FROM sales.products p
            )
            SELECT o.quantity
            FROM sales.orders o
            LIMIT 100
        """, True)

    def test_05_unauthorized_shadowed_table(self):
        self.check("""
            WITH customers AS (
                SELECT o.quantity
                FROM sales.orders o
            )
            SELECT c.quantity
            FROM private.customers c
            LIMIT 100
        """, False)

    def test_06_unauthorized_unused_cte(self):
        self.check("""
            WITH unused AS (
                SELECT c.quantity
                FROM private.customers c
            )
            SELECT o.quantity
            FROM sales.orders o
            LIMIT 100
        """, False)

    def test_07_mixed_case_correlation(self):
        self.check("""
            SELECT O.quantity
            FROM sales.orders O
            WHERE EXISTS (
                SELECT 1
                FROM sales.products P
                WHERE p.product_id = o.product_id
            )
            LIMIT 100
        """, True)

    def test_08_local_alias_shadowing(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE EXISTS (
                SELECT 1
                FROM sales.products O
                WHERE o.product_id = 10
            )
            LIMIT 100
        """, True)

    def test_09_unauthorized_shadowed_column(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE EXISTS (
                SELECT 1
                FROM sales.products O
                WHERE o.quantity > 10
            )
            LIMIT 100
        """, False)

    def test_10_nested_correlation(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE EXISTS (
                    SELECT 1
                    FROM sales.orders x
                    WHERE x.product_id = p.product_id
                    AND x.quantity = o.quantity
                )
            )
            LIMIT 100
        """, True)

    def test_11_mixed_case_scoped_join(self):
        self.check("""
            SELECT O.quantity
            FROM sales.orders O
            JOIN sales.products P
            ON o.product_id = p.product_id
            WHERE o.tenant_id = 100
            AND p.tenant_id = 100
            LIMIT 100
        """, True, SCOPED_POLICY)

    def test_12_mixed_case_missing_scope(self):
        self.check("""
            SELECT O.quantity
            FROM sales.orders O
            JOIN sales.products P
            ON o.product_id = p.product_id
            WHERE o.tenant_id = 100
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_13_mixed_case_parameterized_scope(self):
        self.check("""
            SELECT O.quantity
            FROM sales.orders O
            JOIN sales.products P
            ON o.product_id = p.product_id
            WHERE o.tenant_id = $1
            AND p.tenant_id = $1
            LIMIT 100
        """, True, SCOPED_POLICY, (100,))

    def test_14_repeated_physical_source(self):
        self.check("""
            SELECT a.quantity, b.quantity
            FROM sales.orders a
            JOIN sales.orders b
            ON a.product_id = b.product_id
            LIMIT 100
        """, True)

    def test_15_unqualified_physical_table(self):
        self.check("""
            SELECT o.quantity
            FROM orders o
            WHERE EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE p.product_id = o.product_id
            )
            LIMIT 100
        """, False)

    def test_16_cross_database_reference(self):
        self.check("""
            SELECT o.quantity
            FROM otherdb.sales.orders o
            LIMIT 100
        """, False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
