"""Complex SQL regression tests for JAI Stage 3."""

import unittest

from langflow.semantic_gateway.contracts import CompiledQuery
from langflow.semantic_gateway.sql_policy import (
    SQLPolicy,
    TablePolicy,
    ScopeConstraint,
)
from langflow.semantic_gateway.sql_validator import validate_sql


POLICY = SQLPolicy(
    policy_id="complex-regression",
    tenant_id="test-tenant",
    scope_mode="unrestricted_approved",
    allowed_tables=(
        TablePolicy(
            schema_name="sales",
            table_name="orders",
            allowed_columns=frozenset({
                "order_id",
                "product_id",
                "quantity",
                "tenant_id",
            }),
        ),
        TablePolicy(
            schema_name="sales",
            table_name="products",
            allowed_columns=frozenset({
                "product_id",
                "product_name",
                "tenant_id",
            }),
        ),
    ),
)

SCOPED_POLICY = SQLPolicy(
    policy_id="complex-scoped",
    tenant_id="test-tenant",
    scope_mode="required_predicates",
    allowed_tables=POLICY.allowed_tables,
    required_scope=(
        ScopeConstraint(
            schema_name="sales",
            table_name="orders",
            column_name="tenant_id",
            value=100,
        ),
        ScopeConstraint(
            schema_name="sales",
            table_name="products",
            column_name="tenant_id",
            value=100,
        ),
    ),
)

JOIN_SQL = """
SELECT p.product_name, SUM(o.quantity)
FROM sales.orders o
JOIN sales.products p
ON o.product_id = p.product_id
GROUP BY p.product_name
LIMIT 100
"""

CTE_SQL = """
WITH totals AS (
    SELECT product_id, SUM(quantity) AS units
    FROM sales.orders
    GROUP BY product_id
)
SELECT product_id, units
FROM totals
LIMIT 100
"""

SUBQUERY_SQL = """
SELECT t.product_id, t.units
FROM (
    SELECT product_id, SUM(quantity) AS units
    FROM sales.orders
    GROUP BY product_id
) t
LIMIT 100
"""


class TestComplexSQL(unittest.TestCase):

    def check(
        self,
        sql,
        expected,
        parameters=(),
        policy=POLICY,
    ):
        result = validate_sql(
            CompiledQuery(
                trace_id="complex-test",
                sql=sql,
                parameters=parameters,
            ),
            policy,
        )

        print(
            "\n",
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

    def test_01_valid_join(self):
        self.check(JOIN_SQL, True)

    def test_02_valid_cte(self):
        self.check(CTE_SQL, True)

    def test_03_valid_subquery(self):
        self.check(SUBQUERY_SQL, True)

    def test_04_ambiguous_column(self):
        self.check("""
            SELECT product_id
            FROM sales.orders o
            JOIN sales.products p
            ON o.product_id = p.product_id
            LIMIT 100
        """, False)

    def test_05_unknown_join_column(self):
        self.check("""
            SELECT p.secret_column
            FROM sales.orders o
            JOIN sales.products p
            ON o.product_id = p.product_id
            LIMIT 100
        """, False)

    def test_06_unknown_join_table(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            JOIN private.customers c
            ON o.order_id = c.customer_id
            LIMIT 100
        """, False)

    def test_07_hidden_cte_table(self):
        self.check("""
            WITH hidden AS (
                SELECT customer_id
                FROM private.customers
            )
            SELECT customer_id
            FROM hidden
            LIMIT 100
        """, False)

    def test_08_hidden_cte_column(self):
        self.check("""
            WITH hidden AS (
                SELECT secret_column AS units
                FROM sales.orders
            )
            SELECT units
            FROM hidden
            LIMIT 100
        """, False)

    def test_09_hidden_subquery_column(self):
        self.check("""
            SELECT t.units
            FROM (
                SELECT secret_column AS units
                FROM sales.orders
            ) t
            LIMIT 100
        """, False)

    def test_10_unknown_derived_column(self):
        self.check("""
            SELECT t.secret_column
            FROM (
                SELECT quantity
                FROM sales.orders
            ) t
            LIMIT 100
        """, False)

    def test_11_unsafe_nested_function(self):
        self.check("""
            WITH t AS (
                SELECT pg_sleep(1) AS units
                FROM sales.orders
            )
            SELECT units
            FROM t
            LIMIT 100
        """, False)

    def test_12_cross_join(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            CROSS JOIN sales.products p
            LIMIT 100
        """, False)

    def test_13_outer_join(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            LEFT JOIN sales.products p
            ON o.product_id = p.product_id
            LIMIT 100
        """, True)

    def test_14_join_using(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            JOIN sales.products p
            USING (product_id)
            LIMIT 100
        """, False)

    def test_15_recursive_cte(self):
        self.check("""
            WITH RECURSIVE t AS (
                SELECT quantity
                FROM sales.orders
            )
            SELECT quantity
            FROM t
            LIMIT 100
        """, False)

    def test_16_nested_wildcard(self):
        self.check("""
            SELECT t.quantity
            FROM (
                SELECT *
                FROM sales.orders
            ) t
            LIMIT 100
        """, False)

    def test_17_missing_outer_limit(self):
        self.check("""
            WITH t AS (
                SELECT quantity
                FROM sales.orders
            )
            SELECT quantity FROM t
        """, False)

    def test_18_excessive_nested_limit(self):
        self.check("""
            SELECT t.quantity
            FROM (
                SELECT quantity
                FROM sales.orders
                LIMIT 10001
            ) t
            LIMIT 100
        """, False)

    def test_19_complex_scope_fail_closed(self):
        self.check(
            JOIN_SQL,
            False,
            policy=SCOPED_POLICY,
        )

    def test_20_cte_scope_fail_closed(self):
        self.check(
            CTE_SQL,
            False,
            policy=SCOPED_POLICY,
        )

    def test_21_parameterised_cte(self):
        self.check("""
            WITH t AS (
                SELECT quantity
                FROM sales.orders
                WHERE order_id = $1
            )
            SELECT quantity
            FROM t
            LIMIT 100
        """, True, (100,))

    def test_22_missing_cte_parameter(self):
        self.check("""
            WITH t AS (
                SELECT quantity
                FROM sales.orders
                WHERE order_id = $1
            )
            SELECT quantity
            FROM t
            LIMIT 100
        """, False)

    def test_23_duplicate_table_alias(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            JOIN sales.products o
            ON o.product_id = o.product_id
            LIMIT 100
        """, False)

    def test_24_unused_unauthorised_cte(self):
        self.check("""
            WITH hidden AS (
                SELECT customer_id
                FROM private.customers
            )
            SELECT quantity
            FROM sales.orders
            LIMIT 100
        """, False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
