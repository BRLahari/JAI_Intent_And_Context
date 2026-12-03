"""Advanced analytical SQL tests for JAI Stage 3."""

import unittest

from langflow.semantic_gateway.contracts import CompiledQuery
from langflow.semantic_gateway.sql_validator import validate_sql

from test_sql_complex import POLICY, SCOPED_POLICY


class TestAnalyticalSQL(unittest.TestCase):

    def check(
        self,
        sql,
        expected=True,
        policy=POLICY,
        parameters=(),
    ):

        result = validate_sql(
            CompiledQuery(
                trace_id="analytics-test",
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

    def test_01_row_number(self):
        self.check("""
            SELECT product_id,
                   ROW_NUMBER() OVER (
                       ORDER BY quantity DESC
                   ) AS rn
            FROM sales.orders
            LIMIT 100
        """)

    def test_02_rank(self):
        self.check("""
            SELECT product_id,
                   RANK() OVER (
                       ORDER BY quantity DESC
                   ) AS ranking
            FROM sales.orders
            LIMIT 100
        """)

    def test_03_dense_rank(self):
        self.check("""
            SELECT product_id,
                   DENSE_RANK() OVER (
                       ORDER BY quantity DESC
                   ) AS ranking
            FROM sales.orders
            LIMIT 100
        """)

    def test_04_lag(self):
        self.check("""
            SELECT product_id,
                   LAG(quantity, 1) OVER (
                       PARTITION BY product_id
                       ORDER BY order_id
                   ) AS previous_quantity
            FROM sales.orders
            LIMIT 100
        """)

    def test_05_lead(self):
        self.check("""
            SELECT product_id,
                   LEAD(quantity, 1) OVER (
                       PARTITION BY product_id
                       ORDER BY order_id
                   ) AS next_quantity
            FROM sales.orders
            LIMIT 100
        """)

    def test_06_running_total(self):
        self.check("""
            SELECT product_id,
                   SUM(quantity) OVER (
                       PARTITION BY product_id
                       ORDER BY order_id
                       ROWS BETWEEN UNBOUNDED PRECEDING
                       AND CURRENT ROW
                   ) AS running_total
            FROM sales.orders
            LIMIT 100
        """)

    def test_07_moving_average(self):
        self.check("""
            SELECT product_id,
                   AVG(quantity) OVER (
                       PARTITION BY product_id
                       ORDER BY order_id
                       ROWS BETWEEN 2 PRECEDING
                       AND CURRENT ROW
                   ) AS moving_average
            FROM sales.orders
            LIMIT 100
        """)

    def test_08_percentile(self):
        self.check("""
            SELECT PERCENTILE_CONT(0.5)
                   WITHIN GROUP (
                       ORDER BY quantity
                   ) AS median
            FROM sales.orders
            LIMIT 100
        """)

    def test_09_aggregate_filter(self):
        self.check("""
            SELECT SUM(quantity)
                   FILTER (
                       WHERE quantity > 10
                   ) AS filtered_quantity
            FROM sales.orders
            LIMIT 100
        """)

    def test_10_statistical_functions(self):
        self.check("""
            SELECT STDDEV(quantity),
                   VARIANCE(quantity),
                   STDDEV_POP(quantity),
                   VAR_POP(quantity)
            FROM sales.orders
            LIMIT 100
        """)

    def test_11_window_with_cte(self):
        self.check("""
            WITH ranked AS (
                SELECT product_id,
                       quantity,
                       ROW_NUMBER() OVER (
                           PARTITION BY product_id
                           ORDER BY quantity DESC
                       ) AS rn
                FROM sales.orders
            )
            SELECT product_id, quantity
            FROM ranked
            WHERE rn = 1
            LIMIT 100
        """)

    def test_12_window_with_join(self):
        self.check("""
            SELECT p.product_name,
                   o.quantity,
                   RANK() OVER (
                       ORDER BY o.quantity DESC
                   ) AS ranking
            FROM sales.orders o
            JOIN sales.products p
            ON o.product_id = p.product_id
            LIMIT 100
        """)

    def test_13_unauthorized_partition_column(self):
        self.check("""
            SELECT ROW_NUMBER() OVER (
                PARTITION BY secret_column
                ORDER BY quantity
            )
            FROM sales.orders
            LIMIT 100
        """, False)

    def test_14_unauthorized_order_column(self):
        self.check("""
            SELECT RANK() OVER (
                ORDER BY secret_column
            )
            FROM sales.orders
            LIMIT 100
        """, False)

    def test_15_unsafe_window_function(self):
        self.check("""
            SELECT pg_sleep(10) OVER ()
            FROM sales.orders
            LIMIT 100
        """, False)

    def test_16_unauthorized_filter_column(self):
        self.check("""
            SELECT SUM(quantity)
            FILTER (
                WHERE secret_column = 1
            )
            FROM sales.orders
            LIMIT 100
        """, False)

    def test_17_unauthorized_percentile_column(self):
        self.check("""
            SELECT PERCENTILE_CONT(0.5)
            WITHIN GROUP (
                ORDER BY secret_column
            )
            FROM sales.orders
            LIMIT 100
        """, False)

    def test_18_scoped_window(self):
        self.check("""
            SELECT product_id,
                   RANK() OVER (
                       ORDER BY quantity DESC
                   )
            FROM sales.orders
            WHERE tenant_id = 100
            LIMIT 100
        """, True, SCOPED_POLICY)

    def test_19_missing_scope(self):
        self.check("""
            SELECT product_id,
                   RANK() OVER (
                       ORDER BY quantity DESC
                   )
            FROM sales.orders
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_20_filter_is_not_tenant_scope(self):
        self.check("""
            SELECT SUM(quantity)
            FILTER (
                WHERE tenant_id = 100
            )
            FROM sales.orders
            LIMIT 100
        """, False, SCOPED_POLICY)

    def test_21_window_without_limit(self):
        self.check("""
            SELECT RANK() OVER (
                ORDER BY quantity DESC
            )
            FROM sales.orders
        """, False)

    def test_22_function_policy_restriction(self):

        restricted = POLICY.model_copy(
            update={
                "allowed_functions":
                    POLICY.allowed_functions
                    - {"RANK"}
            }
        )

        self.check("""
            SELECT RANK() OVER (
                ORDER BY quantity DESC
            )
            FROM sales.orders
            LIMIT 100
        """, False, restricted)

    def test_23_parameterised_window_query(self):
        self.check("""
            SELECT product_id,
                   LAG(quantity, 1) OVER (
                       ORDER BY order_id
                   )
            FROM sales.orders
            WHERE product_id = $1
            LIMIT 100
        """, True, POLICY, (10,))

    def test_24_unsafe_function_in_window_order(self):
        self.check("""
            SELECT ROW_NUMBER() OVER (
                ORDER BY pg_sleep(10)
            )
            FROM sales.orders
            LIMIT 100
        """, False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
