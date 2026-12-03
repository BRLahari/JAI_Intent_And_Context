"""Set-operation validation for the JAI Semantic Gateway."""

import unittest

from langflow.semantic_gateway.contracts import CompiledQuery
from langflow.semantic_gateway.sql_validator import validate_sql

from test_sql_complex import POLICY, SCOPED_POLICY


class TestSetOperations(unittest.TestCase):

    def check(
        self,
        sql,
        expected=True,
        policy=POLICY,
        parameters=(),
    ):

        result = validate_sql(
            CompiledQuery(
                trace_id="set-operation-test",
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

    def query(self, operation, suffix="LIMIT 100"):

        return f"""
            SELECT product_id FROM sales.orders
            {operation}
            SELECT product_id FROM sales.products
            {suffix}
        """

    def test_01_union(self):
        self.check(self.query("UNION"))

    def test_02_union_all(self):
        self.check(self.query("UNION ALL"))

    def test_03_intersect(self):
        self.check(self.query("INTERSECT"))

    def test_04_except(self):
        self.check(self.query("EXCEPT"))

    def test_05_intersect_all(self):
        self.check(self.query("INTERSECT ALL"))

    def test_06_except_all(self):
        self.check(self.query("EXCEPT ALL"))

    def test_07_nested_set_operation(self):
        self.check("""
            SELECT product_id FROM sales.orders
            UNION ALL
            SELECT product_id FROM sales.products
            EXCEPT
            SELECT product_id FROM sales.orders
            LIMIT 100
        """)

    def test_08_set_operation_in_cte(self):
        self.check("""
            WITH combined AS (
                SELECT product_id FROM sales.orders
                UNION ALL
                SELECT product_id FROM sales.products
            )
            SELECT product_id
            FROM combined
            LIMIT 100
        """)

    def test_09_set_operation_in_derived_table(self):
        self.check("""
            SELECT c.product_id
            FROM (
                SELECT product_id FROM sales.orders
                UNION ALL
                SELECT product_id FROM sales.products
            ) c
            LIMIT 100
        """)

    def test_10_order_by_output(self):
        self.check(
            self.query(
                "UNION ALL",
                "ORDER BY product_id LIMIT 100",
            )
        )

    def test_11_order_by_position(self):
        self.check(
            self.query(
                "UNION",
                "ORDER BY 1 LIMIT 100",
            )
        )

    def test_12_invalid_order_position(self):
        self.check(
            self.query(
                "UNION",
                "ORDER BY 2 LIMIT 100",
            ),
            False,
        )

    def test_13_invalid_order_column(self):
        self.check(
            self.query(
                "UNION",
                "ORDER BY secret_column LIMIT 100",
            ),
            False,
        )

    def test_14_missing_limit(self):
        self.check(
            self.query("UNION ALL", ""),
            False,
        )

    def test_15_excessive_limit(self):
        self.check(
            self.query("UNION ALL", "LIMIT 999999"),
            False,
        )

    def test_16_column_count_mismatch(self):
        self.check("""
            SELECT product_id, quantity
            FROM sales.orders
            UNION ALL
            SELECT product_id
            FROM sales.products
            LIMIT 100
        """, False)

    def test_17_unauthorized_second_table(self):
        self.check("""
            SELECT product_id FROM sales.orders
            UNION ALL
            SELECT product_id FROM private.customers
            LIMIT 100
        """, False)

    def test_18_unauthorized_second_column(self):
        self.check("""
            SELECT product_id FROM sales.orders
            UNION ALL
            SELECT secret_column FROM sales.products
            LIMIT 100
        """, False)

    def test_19_unsafe_function(self):
        self.check("""
            SELECT product_id FROM sales.orders
            UNION ALL
            SELECT pg_sleep(10) FROM sales.products
            LIMIT 100
        """, False)

    def test_20_wildcard(self):
        self.check("""
            SELECT * FROM sales.orders
            UNION ALL
            SELECT * FROM sales.products
            LIMIT 100
        """, False)

    def test_21_valid_scope(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE o.tenant_id = 100
            UNION ALL
            SELECT p.product_id
            FROM sales.products p
            WHERE p.tenant_id = 100
            LIMIT 100
        """, True, SCOPED_POLICY)

    def test_22_missing_second_scope(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE o.tenant_id = 100
            UNION ALL
            SELECT p.product_id
            FROM sales.products p
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_23_missing_first_scope(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            UNION ALL
            SELECT p.product_id
            FROM sales.products p
            WHERE p.tenant_id = 100
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_24_wrong_tenant(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE o.tenant_id = 100
            UNION ALL
            SELECT p.product_id
            FROM sales.products p
            WHERE p.tenant_id = 200
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_25_scope_or_bypass(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE o.tenant_id = 100
            UNION ALL
            SELECT p.product_id
            FROM sales.products p
            WHERE p.tenant_id = 100 OR 1 = 1
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_26_parameterized_scope(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE o.tenant_id = $1
            UNION ALL
            SELECT p.product_id
            FROM sales.products p
            WHERE p.tenant_id = $1
            LIMIT 100
        """, True, SCOPED_POLICY, (100,))

    def test_27_missing_parameter(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE o.tenant_id = $1
            UNION ALL
            SELECT p.product_id
            FROM sales.products p
            WHERE p.tenant_id = $1
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_28_nested_scope_bypass(self):
        self.check("""
            SELECT o.product_id
            FROM sales.orders o
            WHERE o.tenant_id = 100
            UNION ALL
            SELECT p.product_id
            FROM sales.products p
            WHERE p.tenant_id = 100
            EXCEPT
            SELECT x.product_id
            FROM sales.orders x
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_29_unauthorized_cte_branch(self):
        self.check("""
            WITH combined AS (
                SELECT product_id FROM sales.orders
                UNION ALL
                SELECT product_id FROM private.customers
            )
            SELECT product_id
            FROM combined
            LIMIT 100
        """, False)

    def test_30_multiple_statements(self):
        self.check("""
            SELECT product_id FROM sales.orders
            UNION ALL
            SELECT product_id FROM sales.products
            LIMIT 100;
            DELETE FROM sales.orders;
        """, False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
