"""Multi-table mandatory scope tests for JAI Stage 3."""

import unittest

from langflow.semantic_gateway.contracts import CompiledQuery
from langflow.semantic_gateway.sql_validator import validate_sql

from test_sql_complex import SCOPED_POLICY


JOIN = """
SELECT p.product_name, SUM(o.quantity)
FROM sales.orders o
JOIN sales.products p
ON o.product_id = p.product_id
"""

END = """
GROUP BY p.product_name
LIMIT 100
"""


class TestMandatoryScope(unittest.TestCase):

    def check(self, sql, expected, parameters=()):
        result = validate_sql(
            CompiledQuery(
                trace_id="scope-security-test",
                sql=sql,
                parameters=parameters,
            ),
            SCOPED_POLICY,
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

    def test_01_both_tables_scoped(self):
        self.check(
            JOIN + """
            WHERE o.tenant_id = 100
            AND p.tenant_id = 100
            """ + END,
            True,
        )

    def test_02_only_orders_scoped(self):
        self.check(
            JOIN + """
            WHERE o.tenant_id = 100
            """ + END,
            False,
        )

    def test_03_only_products_scoped(self):
        self.check(
            JOIN + """
            WHERE p.tenant_id = 100
            """ + END,
            False,
        )

    def test_04_wrong_tenant(self):
        self.check(
            JOIN + """
            WHERE o.tenant_id = 100
            AND p.tenant_id = 200
            """ + END,
            False,
        )

    def test_05_or_bypass(self):
        self.check(
            JOIN + """
            WHERE o.tenant_id = 100
            AND (p.tenant_id = 100 OR 1 = 1)
            """ + END,
            False,
        )

    def test_06_parameterised_scope(self):
        self.check(
            JOIN + """
            WHERE o.tenant_id = $1
            AND p.tenant_id = $1
            """ + END,
            True,
            (100,),
        )

    def test_07_wrong_parameter(self):
        self.check(
            JOIN + """
            WHERE o.tenant_id = $1
            AND p.tenant_id = $1
            """ + END,
            False,
            (200,),
        )

    def test_08_valid_cte_scope(self):
        self.check("""
            WITH totals AS (
                SELECT o.product_id,
                       SUM(o.quantity) AS units
                FROM sales.orders o
                WHERE o.tenant_id = 100
                GROUP BY o.product_id
            )
            SELECT t.product_id, t.units
            FROM totals t
            LIMIT 100
        """, True)

    def test_09_missing_cte_scope(self):
        self.check("""
            WITH totals AS (
                SELECT o.product_id,
                       SUM(o.quantity) AS units
                FROM sales.orders o
                GROUP BY o.product_id
            )
            SELECT t.product_id, t.units
            FROM totals t
            LIMIT 100
        """, False)

    def test_10_valid_derived_scope(self):
        self.check("""
            SELECT t.quantity
            FROM (
                SELECT o.quantity
                FROM sales.orders o
                WHERE o.tenant_id = 100
            ) t
            LIMIT 100
        """, True)

    def test_11_outer_scope_only(self):
        self.check("""
            SELECT t.quantity
            FROM (
                SELECT o.quantity, o.tenant_id
                FROM sales.orders o
            ) t
            WHERE t.tenant_id = 100
            LIMIT 100
        """, False)

    def test_12_self_join_both_scoped(self):
        self.check("""
            SELECT a.quantity, b.quantity
            FROM sales.orders a
            JOIN sales.orders b
            ON a.product_id = b.product_id
            WHERE a.tenant_id = 100
            AND b.tenant_id = 100
            LIMIT 100
        """, True)

    def test_13_self_join_one_scoped(self):
        self.check("""
            SELECT a.quantity, b.quantity
            FROM sales.orders a
            JOIN sales.orders b
            ON a.product_id = b.product_id
            WHERE a.tenant_id = 100
            LIMIT 100
        """, False)

    def test_14_ambiguous_scope_column(self):
        self.check(
            JOIN + """
            WHERE tenant_id = 100
            """ + END,
            False,
        )

    def test_15_scope_only_in_join(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            JOIN sales.products p
            ON o.product_id = p.product_id
            AND p.tenant_id = 100
            WHERE o.tenant_id = 100
            LIMIT 100
        """, False)

    def test_16_negated_scope(self):
        self.check(
            JOIN + """
            WHERE o.tenant_id = 100
            AND NOT (p.tenant_id = 100)
            """ + END,
            False,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
