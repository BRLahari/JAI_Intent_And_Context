"""Security regression tests for scoped outer joins."""

import unittest

from langflow.semantic_gateway.contracts import CompiledQuery
from langflow.semantic_gateway.sql_validator import validate_sql

from test_sql_complex import SCOPED_POLICY


class TestOuterJoinSecurity(unittest.TestCase):

    def check(
        self,
        sql,
        expected,
        parameters=(),
        error_code=None,
    ):

        result = validate_sql(
            CompiledQuery(
                trace_id="outer-security-test",
                sql=sql,
                parameters=parameters,
            ),
            SCOPED_POLICY,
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

    def test_01_prefiltered_parameterized_join(self):

        self.check("""
            SELECT o.order_id, p.product_name
            FROM (
                SELECT x.order_id, x.product_id
                FROM sales.orders x
                WHERE x.tenant_id = $1
            ) o
            LEFT JOIN (
                SELECT y.product_id, y.product_name
                FROM sales.products y
                WHERE y.tenant_id = $1
            ) p
            ON o.product_id = p.product_id
            LIMIT 100
        """, True, (100,))

    def test_02_prefiltered_cte_join(self):

        self.check("""
            WITH scoped_orders AS (
                SELECT x.order_id, x.product_id
                FROM sales.orders x
                WHERE x.tenant_id = 100
            ),
            scoped_products AS (
                SELECT y.product_id, y.product_name
                FROM sales.products y
                WHERE y.tenant_id = 100
            )
            SELECT o.order_id, p.product_name
            FROM scoped_orders o
            FULL JOIN scoped_products p
            ON o.product_id = p.product_id
            LIMIT 100
        """, True)

    def test_03_direct_scoped_source_rejected(self):

        self.check("""
            SELECT o.order_id, p.product_name
            FROM sales.orders o
            LEFT JOIN sales.products p
            ON o.product_id = p.product_id
            WHERE o.tenant_id = 100
            AND p.tenant_id = 100
            LIMIT 100
        """, False,
            error_code=(
                "OUTER_JOIN_REQUIRES_PREFILTERED_SOURCE"
            ),
        )

    def test_04_partially_prefiltered_join(self):

        self.check("""
            SELECT o.order_id, p.product_name
            FROM (
                SELECT x.order_id, x.product_id
                FROM sales.orders x
                WHERE x.tenant_id = 100
            ) o
            LEFT JOIN sales.products p
            ON o.product_id = p.product_id
            WHERE p.tenant_id = 100
            LIMIT 100
        """, False,
            error_code=(
                "OUTER_JOIN_REQUIRES_PREFILTERED_SOURCE"
            ),
        )

    def test_05_nested_outer_join_rejected(self):

        self.check("""
            WITH joined AS (
                SELECT o.order_id, p.product_name
                FROM sales.orders o
                LEFT JOIN sales.products p
                ON o.product_id = p.product_id
                WHERE o.tenant_id = 100
                AND p.tenant_id = 100
            )
            SELECT order_id, product_name
            FROM joined
            LIMIT 100
        """, False,
            error_code=(
                "OUTER_JOIN_REQUIRES_PREFILTERED_SOURCE"
            ),
        )

    def test_06_prefiltered_wrong_tenant(self):

        self.check("""
            SELECT o.order_id, p.product_name
            FROM (
                SELECT x.order_id, x.product_id
                FROM sales.orders x
                WHERE x.tenant_id = $1
            ) o
            RIGHT JOIN (
                SELECT y.product_id, y.product_name
                FROM sales.products y
                WHERE y.tenant_id = $2
            ) p
            ON o.product_id = p.product_id
            LIMIT 100
        """, False, (100, 200),
            error_code="REQUIRED_SCOPE_MISSING",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
