"""EXISTS and NOT EXISTS validation for JAI."""

import unittest

from langflow.semantic_gateway.contracts import CompiledQuery
from langflow.semantic_gateway.sql_validator import validate_sql

from test_sql_complex import POLICY, SCOPED_POLICY


class TestExists(unittest.TestCase):

    def check(
        self,
        sql,
        expected=True,
        policy=POLICY,
        parameters=(),
    ):

        result = validate_sql(
            CompiledQuery(
                trace_id="exists-test",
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

    def test_01_exists(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE EXISTS (
                SELECT 1 FROM sales.products p
            )
            LIMIT 100
        """)

    def test_02_not_exists(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE NOT EXISTS (
                SELECT 1 FROM sales.products p
            )
            LIMIT 100
        """)

    def test_03_correlated_exists(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE p.product_id = o.product_id
            )
            LIMIT 100
        """)

    def test_04_correlated_not_exists(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE NOT EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE p.product_id = o.product_id
            )
            LIMIT 100
        """)

    def test_05_nested_exists(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE EXISTS (
                    SELECT 1
                    FROM sales.orders x
                    WHERE x.product_id = p.product_id
                )
            )
            LIMIT 100
        """)

    def test_06_exists_in_projection(self):
        self.check("""
            SELECT o.product_id,
                EXISTS (
                    SELECT 1
                    FROM sales.products p
                    WHERE p.product_id = o.product_id
                ) AS product_exists
            FROM sales.orders o
            LIMIT 100
        """)

    def test_07_exists_inside_cte(self):
        self.check("""
            WITH matched AS (
                SELECT o.product_id
                FROM sales.orders o
                WHERE EXISTS (
                    SELECT 1
                    FROM sales.products p
                    WHERE p.product_id = o.product_id
                )
            )
            SELECT product_id
            FROM matched
            LIMIT 100
        """)

    def test_08_multiple_exists(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE p.product_id = o.product_id
            )
            AND NOT EXISTS (
                SELECT 1
                FROM sales.orders x
                WHERE x.quantity > o.quantity
            )
            LIMIT 100
        """)

    def test_09_exists_with_set_operation(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE EXISTS (
                SELECT p.product_id
                FROM sales.products p
                UNION ALL
                SELECT x.product_id
                FROM sales.orders x
            )
            LIMIT 100
        """)

    def test_10_valid_scoped_exists(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE o.tenant_id = 100
            AND EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE p.product_id = o.product_id
                AND p.tenant_id = 100
            )
            LIMIT 100
        """, True, SCOPED_POLICY)

    def test_11_valid_scoped_not_exists(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE o.tenant_id = 100
            AND NOT EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE p.product_id = o.product_id
                AND p.tenant_id = 100
            )
            LIMIT 100
        """, True, SCOPED_POLICY)

    def test_12_parameterized_scope(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE o.tenant_id = $1
            AND EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE p.tenant_id = $1
                AND p.product_id = o.product_id
            )
            LIMIT 100
        """, True, SCOPED_POLICY, (100,))

    def test_13_unauthorized_inner_table(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE EXISTS (
                SELECT 1 FROM private.customers
            )
            LIMIT 100
        """, False)

    def test_14_unauthorized_inner_column(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE p.secret_column = 1
            )
            LIMIT 100
        """, False)

    def test_15_unauthorized_outer_column(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE p.product_id = o.secret_column
            )
            LIMIT 100
        """, False)

    def test_16_unknown_outer_alias(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE p.product_id = z.product_id
            )
            LIMIT 100
        """, False)

    def test_17_missing_inner_scope(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE o.tenant_id = 100
            AND EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE p.product_id = o.product_id
            )
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_18_missing_outer_scope(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE p.tenant_id = 100
            )
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_19_wrong_inner_tenant(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE o.tenant_id = 100
            AND EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE p.tenant_id = 200
            )
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_20_inner_scope_or_bypass(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE o.tenant_id = 100
            AND EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE p.tenant_id = 100 OR 1 = 1
            )
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_21_outer_scope_or_bypass(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE o.tenant_id = 100
            OR EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE p.tenant_id = 100
            )
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_22_correlation_not_scope_proof(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE o.tenant_id = 100
            AND EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE p.tenant_id = o.tenant_id
            )
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_23_unsafe_function(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE EXISTS (
                SELECT pg_sleep(10)
                FROM sales.products p
            )
            LIMIT 100
        """, False)

    def test_24_missing_limit(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE EXISTS (
                SELECT 1 FROM sales.products p
            )
        """, False)

    def test_25_not_exists_missing_scope(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE o.tenant_id = 100
            AND NOT EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE p.product_id = o.product_id
            )
            LIMIT 100
        """, False, SCOPED_POLICY)


if __name__ == "__main__":
    unittest.main(verbosity=2)
