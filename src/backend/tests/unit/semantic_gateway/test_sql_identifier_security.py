"""PostgreSQL identifier security regression tests."""

import unittest

from langflow.semantic_gateway.contracts import CompiledQuery
from langflow.semantic_gateway.sql_validator import validate_sql

from test_sql_complex import POLICY


class TestIdentifierSecurity(unittest.TestCase):

    def check(self, sql, expected, error_code=None):

        result = validate_sql(
            CompiledQuery(
                trace_id="identifier-security-test",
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

    def test_01_uppercase_identifiers(self):
        self.check("""
            SELECT O.QUANTITY
            FROM SALES.ORDERS O
            LIMIT 100
        """, True)

    def test_02_mixed_case_alias(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders O
            LIMIT 100
        """, True)

    def test_03_quoted_alias(self):
        self.check("""
            SELECT "O".quantity
            FROM sales.orders "O"
            LIMIT 100
        """, True)

    def test_04_quoted_alias_mismatch(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders "O"
            LIMIT 100
        """, False)

    def test_05_case_collision(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            JOIN sales.products O
            ON o.product_id = O.product_id
            LIMIT 100
        """, False, "DUPLICATE_SOURCE_IDENTIFIER")

    def test_06_quoted_distinct_aliases(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            JOIN sales.products "O"
            ON o.product_id = "O".product_id
            LIMIT 100
        """, True)

    def test_07_long_simple_alias(self):

        alias = "a" * 64

        self.check(f"""
            SELECT {alias}.quantity
            FROM sales.orders {alias}
            LIMIT 100
        """, False, "UNSUPPORTED_IDENTIFIER_LENGTH")

    def test_08_long_complex_alias(self):

        alias = "a" * 64

        self.check(f"""
            SELECT {alias}.quantity
            FROM sales.orders {alias}
            JOIN sales.products p
            ON {alias}.product_id = p.product_id
            LIMIT 100
        """, False, "UNSUPPORTED_IDENTIFIER_LENGTH")

    def test_09_maximum_identifier_length(self):

        alias = "a" * 63

        self.check(f"""
            SELECT {alias}.quantity
            FROM sales.orders {alias}
            LIMIT 100
        """, True)

    def test_10_uppercase_complex(self):
        self.check("""
            SELECT O.QUANTITY
            FROM SALES.ORDERS O
            JOIN SALES.PRODUCTS P
            ON O.PRODUCT_ID = P.PRODUCT_ID
            LIMIT 100
        """, True)

    def test_11_duplicate_normalized_cte(self):
        self.check("""
            WITH result AS (
                SELECT o.quantity
                FROM sales.orders o
            ),
            RESULT AS (
                SELECT x.quantity
                FROM sales.orders x
            )
            SELECT quantity
            FROM result
            LIMIT 100
        """, False, "DUPLICATE_CTE_IDENTIFIER")

    def test_12_distinct_quoted_ctes(self):
        self.check("""
            WITH result AS (
                SELECT o.quantity
                FROM sales.orders o
            ),
            "RESULT" AS (
                SELECT x.quantity
                FROM sales.orders x
            )
            SELECT quantity
            FROM result
            LIMIT 100
        """, True)

    def test_13_unicode_unquoted(self):
        self.check("""
            SELECT café.quantity
            FROM sales.orders café
            LIMIT 100
        """, False, "UNSUPPORTED_UNQUOTED_IDENTIFIER")

    def test_14_unicode_quoted(self):
        self.check("""
            SELECT "café".quantity
            FROM sales.orders "café"
            LIMIT 100
        """, True)

    def test_15_unicode_byte_length(self):

        alias = "é" * 32

        self.check(f"""
            SELECT "{alias}".quantity
            FROM sales.orders "{alias}"
            LIMIT 100
        """, False, "UNSUPPORTED_IDENTIFIER_LENGTH")

    def test_16_quoted_lowercase_collision(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            JOIN sales.products "o"
            ON o.product_id = "o".product_id
            LIMIT 100
        """, False, "DUPLICATE_SOURCE_IDENTIFIER")

    def test_17_independent_scope_aliases(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE o.quantity > (
                SELECT AVG(o.quantity)
                FROM sales.orders o
            )
            LIMIT 100
        """, True)

    def test_18_long_projection_alias(self):

        alias = "a" * 64

        self.check(f"""
            SELECT quantity AS "{alias}"
            FROM sales.orders
            LIMIT 100
        """, False, "UNSUPPORTED_IDENTIFIER_LENGTH")


if __name__ == "__main__":
    unittest.main(verbosity=2)
