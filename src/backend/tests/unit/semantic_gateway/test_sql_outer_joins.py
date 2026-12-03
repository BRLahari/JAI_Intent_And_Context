"""Outer JOIN validation for the JAI Semantic Gateway."""

import unittest

from langflow.semantic_gateway.contracts import CompiledQuery
from langflow.semantic_gateway.sql_validator import validate_sql

from test_sql_complex import POLICY, SCOPED_POLICY


class TestOuterJoins(unittest.TestCase):

    def check(
        self,
        sql,
        expected=True,
        policy=POLICY,
        parameters=(),
    ):

        result = validate_sql(
            CompiledQuery(
                trace_id="outer-join-test",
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

    def join_query(self, join_type, where=""):

        return f"""
            SELECT o.order_id, p.product_name
            FROM sales.orders o
            {join_type} sales.products p
            ON o.product_id = p.product_id
            {where}
            LIMIT 100
        """

    def test_01_left_join(self):
        self.check(self.join_query("LEFT JOIN"))

    def test_02_right_join(self):
        self.check(self.join_query("RIGHT JOIN"))

    def test_03_full_join(self):
        self.check(self.join_query("FULL JOIN"))

    def test_04_left_outer_join(self):
        self.check(self.join_query("LEFT OUTER JOIN"))

    def test_05_right_outer_join(self):
        self.check(self.join_query("RIGHT OUTER JOIN"))

    def test_06_full_outer_join(self):
        self.check(self.join_query("FULL OUTER JOIN"))

    def test_07_scoped_left_join(self):
        self.check(
            self.join_query(
                "LEFT JOIN",
                "WHERE o.tenant_id = 100 "
                "AND p.tenant_id = 100",
            ),
            False,
            SCOPED_POLICY,
        )

    def test_08_scoped_right_join(self):
        self.check(
            self.join_query(
                "RIGHT JOIN",
                "WHERE o.tenant_id = 100 "
                "AND p.tenant_id = 100",
            ),
            False,
            SCOPED_POLICY,
        )

    def test_09_scoped_full_join(self):
        self.check(
            self.join_query(
                "FULL OUTER JOIN",
                "WHERE o.tenant_id = 100 "
                "AND p.tenant_id = 100",
            ),
            False,
            SCOPED_POLICY,
        )

    def test_10_missing_right_scope(self):
        self.check(
            self.join_query(
                "LEFT JOIN",
                "WHERE o.tenant_id = 100",
            ),
            False,
            SCOPED_POLICY,
        )

    def test_11_missing_left_scope(self):
        self.check(
            self.join_query(
                "RIGHT JOIN",
                "WHERE p.tenant_id = 100",
            ),
            False,
            SCOPED_POLICY,
        )

    def test_12_full_join_missing_scope(self):
        self.check(
            self.join_query("FULL JOIN"),
            False,
            SCOPED_POLICY,
        )

    def test_13_wrong_tenant(self):
        self.check(
            self.join_query(
                "LEFT JOIN",
                "WHERE o.tenant_id = 100 "
                "AND p.tenant_id = 200",
            ),
            False,
            SCOPED_POLICY,
        )

    def test_14_or_scope_bypass(self):
        self.check(
            self.join_query(
                "FULL JOIN",
                "WHERE o.tenant_id = 100 "
                "OR p.tenant_id = 100",
            ),
            False,
            SCOPED_POLICY,
        )

    def test_15_on_only_scope(self):
        self.check("""
            SELECT o.order_id, p.product_name
            FROM sales.orders o
            FULL OUTER JOIN sales.products p
            ON o.product_id = p.product_id
            AND o.tenant_id = 100
            AND p.tenant_id = 100
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_16_prefiltered_left_join(self):
        self.check("""
            SELECT o.order_id, p.product_name
            FROM (
                SELECT x.order_id, x.product_id
                FROM sales.orders x
                WHERE x.tenant_id = 100
            ) o
            LEFT JOIN (
                SELECT y.product_id, y.product_name
                FROM sales.products y
                WHERE y.tenant_id = 100
            ) p
            ON o.product_id = p.product_id
            LIMIT 100
        """, True, SCOPED_POLICY)

    def test_17_prefiltered_full_join(self):
        self.check("""
            SELECT o.order_id, p.product_name
            FROM (
                SELECT x.order_id, x.product_id
                FROM sales.orders x
                WHERE x.tenant_id = 100
            ) o
            FULL OUTER JOIN (
                SELECT y.product_id, y.product_name
                FROM sales.products y
                WHERE y.tenant_id = 100
            ) p
            ON o.product_id = p.product_id
            LIMIT 100
        """, True, SCOPED_POLICY)

    def test_18_missing_derived_scope(self):
        self.check("""
            SELECT o.order_id, p.product_name
            FROM (
                SELECT x.order_id, x.product_id
                FROM sales.orders x
                WHERE x.tenant_id = 100
            ) o
            LEFT JOIN (
                SELECT y.product_id, y.product_name
                FROM sales.products y
            ) p
            ON o.product_id = p.product_id
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_19_unauthorized_table(self):
        self.check("""
            SELECT o.order_id
            FROM sales.orders o
            LEFT JOIN private.customers c
            ON o.product_id = c.product_id
            LIMIT 100
        """, False)

    def test_20_unauthorized_column(self):
        self.check("""
            SELECT o.order_id, p.secret_column
            FROM sales.orders o
            LEFT JOIN sales.products p
            ON o.product_id = p.product_id
            LIMIT 100
        """, False)

    def test_21_natural_join_blocked(self):
        self.check("""
            SELECT o.order_id
            FROM sales.orders o
            NATURAL LEFT JOIN sales.products p
            LIMIT 100
        """, False)

    def test_22_using_join_blocked(self):
        self.check("""
            SELECT o.order_id
            FROM sales.orders o
            LEFT JOIN sales.products p
            USING (product_id)
            LIMIT 100
        """, False)

    def test_23_cross_join_blocked(self):
        self.check("""
            SELECT o.order_id
            FROM sales.orders o
            CROSS JOIN sales.products p
            LIMIT 100
        """, False)

    def test_24_parameterized_scope(self):
        self.check(
            self.join_query(
                "LEFT JOIN",
                "WHERE o.tenant_id = $1 "
                "AND p.tenant_id = $1",
            ),
            False,
            SCOPED_POLICY,
            (100,),
        )

    def test_25_wrong_parameterized_scope(self):
        self.check(
            self.join_query(
                "FULL JOIN",
                "WHERE o.tenant_id = $1 "
                "AND p.tenant_id = $1",
            ),
            False,
            SCOPED_POLICY,
            (200,),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
