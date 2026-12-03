"""Scalar and correlated subquery validation for JAI."""

import unittest

from langflow.semantic_gateway.contracts import CompiledQuery
from langflow.semantic_gateway.sql_validator import validate_sql

from test_sql_complex import POLICY, SCOPED_POLICY


class TestSubqueries(unittest.TestCase):

    def check(
        self,
        sql,
        expected=True,
        policy=POLICY,
        parameters=(),
    ):

        result = validate_sql(
            CompiledQuery(
                trace_id="subquery-test",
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

    def test_01_scalar_select(self):
        self.check("""
            SELECT o.product_id,
                (SELECT AVG(x.quantity)
                 FROM sales.orders x) AS avg_quantity
            FROM sales.orders o
            LIMIT 100
        """)

    def test_02_scalar_where(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE o.quantity > (
                SELECT AVG(x.quantity)
                FROM sales.orders x
            )
            LIMIT 100
        """)

    def test_03_in_subquery(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE o.product_id IN (
                SELECT p.product_id
                FROM sales.products p
            )
            LIMIT 100
        """)

    def test_04_not_in_subquery(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE o.product_id NOT IN (
                SELECT p.product_id
                FROM sales.products p
            )
            LIMIT 100
        """)

    def test_05_correlated_scalar(self):
        self.check("""
            SELECT o.product_id,
                (SELECT MAX(x.quantity)
                 FROM sales.orders x
                 WHERE x.product_id = o.product_id)
                 AS max_quantity
            FROM sales.orders o
            LIMIT 100
        """)

    def test_06_correlated_where(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE o.quantity > (
                SELECT AVG(x.quantity)
                FROM sales.orders x
                WHERE x.product_id = o.product_id
            )
            LIMIT 100
        """)

    def test_07_correlated_in(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE o.product_id IN (
                SELECT x.product_id
                FROM sales.orders x
                WHERE x.quantity > o.quantity
            )
            LIMIT 100
        """)

    def test_08_nested_scalar(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE o.quantity > (
                SELECT AVG(x.quantity)
                FROM sales.orders x
                WHERE x.quantity > (
                    SELECT MIN(y.quantity)
                    FROM sales.orders y
                )
            )
            LIMIT 100
        """)

    def test_09_scalar_arithmetic(self):
        self.check("""
            SELECT o.quantity - (
                SELECT AVG(x.quantity)
                FROM sales.orders x
            ) AS difference
            FROM sales.orders o
            LIMIT 100
        """)

    def test_10_scalar_inside_cte(self):
        self.check("""
            WITH result AS (
                SELECT o.quantity,
                    (SELECT AVG(x.quantity)
                     FROM sales.orders x) AS avg_quantity
                FROM sales.orders o
            )
            SELECT quantity, avg_quantity
            FROM result
            LIMIT 100
        """)

    def test_11_scalar_limit(self):
        self.check("""
            SELECT o.quantity,
                (SELECT x.quantity
                 FROM sales.orders x
                 ORDER BY x.quantity
                 LIMIT 1) AS min_quantity
            FROM sales.orders o
            LIMIT 100
        """)

    def test_12_multiple_scalar_subqueries(self):
        self.check("""
            SELECT
                (SELECT MIN(x.quantity)
                 FROM sales.orders x) AS minimum,
                (SELECT MAX(y.quantity)
                 FROM sales.orders y) AS maximum
            FROM sales.orders o
            LIMIT 100
        """)

    def test_13_unauthorized_inner_table(self):
        self.check("""
            SELECT o.quantity,
                (SELECT MAX(x.quantity)
                 FROM private.orders x) AS maximum
            FROM sales.orders o
            LIMIT 100
        """, False)

    def test_14_unauthorized_inner_column(self):
        self.check("""
            SELECT o.quantity,
                (SELECT MAX(x.secret_column)
                 FROM sales.orders x) AS maximum
            FROM sales.orders o
            LIMIT 100
        """, False)

    def test_15_unauthorized_outer_column(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE o.quantity > (
                SELECT AVG(x.quantity)
                FROM sales.orders x
                WHERE x.product_id = o.secret_column
            )
            LIMIT 100
        """, False)

    def test_16_unknown_outer_alias(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE o.quantity > (
                SELECT AVG(x.quantity)
                FROM sales.orders x
                WHERE x.product_id = z.product_id
            )
            LIMIT 100
        """, False)

    def test_17_scalar_multiple_columns(self):
        self.check("""
            SELECT o.quantity,
                (SELECT x.quantity, x.product_id
                 FROM sales.orders x) AS invalid
            FROM sales.orders o
            LIMIT 100
        """, False)

    def test_18_in_multiple_columns(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE o.product_id IN (
                SELECT x.product_id, x.quantity
                FROM sales.orders x
            )
            LIMIT 100
        """, False)

    def test_19_unsafe_inner_function(self):
        self.check("""
            SELECT o.quantity,
                (SELECT pg_sleep(10)
                 FROM sales.orders x) AS unsafe
            FROM sales.orders o
            LIMIT 100
        """, False)

    def test_20_missing_outer_limit(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE o.quantity > (
                SELECT AVG(x.quantity)
                FROM sales.orders x
            )
        """, False)

    def test_21_valid_scoped_correlation(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE o.tenant_id = 100
            AND o.quantity > (
                SELECT AVG(x.quantity)
                FROM sales.orders x
                WHERE x.product_id = o.product_id
                AND x.tenant_id = 100
            )
            LIMIT 100
        """, True, SCOPED_POLICY)

    def test_22_missing_inner_scope(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE o.tenant_id = 100
            AND o.quantity > (
                SELECT AVG(x.quantity)
                FROM sales.orders x
                WHERE x.product_id = o.product_id
            )
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_23_missing_outer_scope(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE o.quantity > (
                SELECT AVG(x.quantity)
                FROM sales.orders x
                WHERE x.tenant_id = 100
            )
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_24_wrong_inner_tenant(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE o.tenant_id = 100
            AND o.quantity > (
                SELECT AVG(x.quantity)
                FROM sales.orders x
                WHERE x.tenant_id = 200
            )
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_25_inner_scope_or_bypass(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE o.tenant_id = 100
            AND o.quantity > (
                SELECT AVG(x.quantity)
                FROM sales.orders x
                WHERE x.tenant_id = 100 OR 1 = 1
            )
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_26_parameterized_scope(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE o.tenant_id = $1
            AND o.quantity > (
                SELECT AVG(x.quantity)
                FROM sales.orders x
                WHERE x.tenant_id = $1
            )
            LIMIT 100
        """, True, SCOPED_POLICY, (100,))

    def test_27_correlation_not_scope_proof(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE o.tenant_id = 100
            AND o.quantity > (
                SELECT AVG(x.quantity)
                FROM sales.orders x
                WHERE x.tenant_id = o.tenant_id
            )
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_28_sibling_scope_reference(self):
        self.check("""
            SELECT
                (SELECT MAX(x.quantity)
                 FROM sales.orders x) AS maximum,
                (SELECT MIN(y.quantity)
                 FROM sales.orders y
                 WHERE y.product_id = x.product_id)
                 AS minimum
            FROM sales.orders o
            LIMIT 100
        """, False)

    def test_29_local_alias_shadowing(self):
        self.check("""
            SELECT o.quantity,
                (SELECT MAX(o.quantity)
                 FROM sales.orders o) AS maximum
            FROM sales.orders o
            LIMIT 100
        """)

    def test_30_unapproved_shadowed_column(self):
        self.check("""
            SELECT o.quantity,
                (SELECT MAX(o.secret_column)
                 FROM sales.orders o) AS maximum
            FROM sales.orders o
            LIMIT 100
        """, False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
