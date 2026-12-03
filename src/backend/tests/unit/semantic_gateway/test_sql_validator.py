"""Independent regression tests for JAI Stage 3 SQL validation."""

import unittest

from langflow.semantic_gateway.contracts import CompiledQuery
from langflow.semantic_gateway.sql_policy import (
    SQLPolicy,
    TablePolicy,
    ScopeConstraint,
)
from langflow.semantic_gateway.sql_validator import validate_sql


SCHEMA = "tahir_amazon_wholesale_intelligence"
TABLE = "amazon_transactions"
SOURCE = f"{SCHEMA}.{TABLE}"

POLICY = SQLPolicy(
    policy_id="amazon-pilot-test",
    tenant_id="test-tenant",
    scope_mode="unrestricted_approved",
    allowed_tables=(
        TablePolicy(
            schema_name=SCHEMA,
            table_name=TABLE,
            allowed_columns=frozenset({
                "transaction_id",
                "quantity",
                "transaction_type_nullable",
                "report_month",
            }),
        ),
    ),
)

SCOPED_POLICY = SQLPolicy(
    policy_id="scoped-test",
    tenant_id="test-tenant",
    scope_mode="required_predicates",
    allowed_tables=POLICY.allowed_tables,
    required_scope=(
        ScopeConstraint(
            schema_name=SCHEMA,
            table_name=TABLE,
            column_name="transaction_type_nullable",
            operator="=",
            value="SALE",
        ),
    ),
)

AGGREGATION_SQL = f"""
SELECT
    sum(CASE WHEN transaction_type_nullable = 'SALE'
        THEN quantity ELSE 0 END)
        "amazon_transactions__classified_sale_units",
    sum(CASE WHEN transaction_type_nullable = 'REFUND'
        THEN quantity ELSE 0 END)
        "amazon_transactions__classified_refund_units",
    sum(CASE WHEN transaction_type_nullable IS NULL
        THEN quantity ELSE 0 END)
        "amazon_transactions__unknown_event_units"
FROM {SOURCE} AS "amazon_transactions"
LIMIT 10000
"""

MONTHLY_SQL = f"""
SELECT
    date_trunc(
        'month',
        ("amazon_transactions".report_month::timestamptz
        AT TIME ZONE 'UTC')
    ) "amazon_transactions__report_month_month",
    sum(CASE WHEN transaction_type_nullable = 'SALE'
        THEN quantity ELSE 0 END)
        "amazon_transactions__classified_sale_units"
FROM {SOURCE} AS "amazon_transactions"
WHERE (
    "amazon_transactions".report_month >= $1::timestamptz
    AND
    "amazon_transactions".report_month <= $2::timestamptz
)
GROUP BY 1
ORDER BY 1 ASC
LIMIT 10000
"""

MONTHLY_PARAMETERS = (
    "2025-07-01T00:00:00.000Z",
    "2025-09-30T23:59:59.999Z",
)


class TestSQLValidator(unittest.TestCase):

    def check(
        self,
        sql,
        expected,
        parameters=(),
        policy=POLICY,
    ):
        query = CompiledQuery(
            trace_id="test-trace",
            sql=sql,
            parameters=parameters,
        )

        result = validate_sql(query, policy)

        print(
            "\n",
            self._testMethodName,
            "=>",
            result.model_dump(),
            flush=True,
        )

        self.assertEqual(
            result.passed,
            expected,
            msg=str(result.errors),
        )

        if expected:
            self.assertFalse(result.errors)
        else:
            self.assertTrue(result.errors)
            self.assertNotIn(
                "INTERNAL_SQL_VALIDATION_ERROR",
                result.errors,
            )

    # Valid queries

    def test_01_cube_aggregation(self):
        self.check(AGGREGATION_SQL, True)

    def test_02_cube_monthly_aggregation(self):
        self.check(
            MONTHLY_SQL,
            True,
            MONTHLY_PARAMETERS,
        )

    def test_03_basic_select(self):
        self.check(
            f"SELECT quantity FROM {SOURCE} LIMIT 10",
            True,
        )

    def test_04_count(self):
        self.check(
            f"SELECT COUNT(*) FROM {SOURCE} LIMIT 10",
            True,
        )

    def test_05_table_alias(self):
        self.check(
            f"SELECT a.quantity FROM {SOURCE} a LIMIT 10",
            True,
        )

    def test_06_parameterised_filter(self):
        self.check(
            f"SELECT quantity FROM {SOURCE} "
            "WHERE transaction_id = $1 LIMIT 10",
            True,
            (100,),
        )

    # Unsafe operations

    def test_07_drop(self):
        self.check(f"DROP TABLE {SOURCE}", False)

    def test_08_delete(self):
        self.check(f"DELETE FROM {SOURCE}", False)

    def test_09_update(self):
        self.check(
            f"UPDATE {SOURCE} SET quantity = 0",
            False,
        )

    def test_10_insert(self):
        self.check(
            f"INSERT INTO {SOURCE} (quantity) VALUES (0)",
            False,
        )

    def test_11_multiple_statements(self):
        self.check(
            f"SELECT quantity FROM {SOURCE} LIMIT 10;"
            f"DELETE FROM {SOURCE};",
            False,
        )

    def test_12_select_into(self):
        self.check(
            f"SELECT quantity INTO new_table "
            f"FROM {SOURCE} LIMIT 10",
            False,
        )

    def test_13_row_lock(self):
        self.check(
            f"SELECT quantity FROM {SOURCE} "
            "LIMIT 10 FOR UPDATE",
            False,
        )

    # Access control

    def test_14_unknown_schema(self):
        self.check(
            f"SELECT quantity FROM public.{TABLE} LIMIT 10",
            False,
        )

    def test_15_unknown_table(self):
        self.check(
            f"SELECT quantity FROM {SCHEMA}.unknown LIMIT 10",
            False,
        )

    def test_16_unknown_column(self):
        self.check(
            f"SELECT secret_column FROM {SOURCE} LIMIT 10",
            False,
        )

    def test_17_unqualified_table(self):
        self.check(
            f"SELECT quantity FROM {TABLE} LIMIT 10",
            False,
        )

    def test_18_wrong_alias(self):
        self.check(
            f"SELECT b.quantity FROM {SOURCE} a LIMIT 10",
            False,
        )

    def test_19_wildcard(self):
        self.check(
            f"SELECT * FROM {SOURCE} LIMIT 10",
            False,
        )

    # Functions and limits

    def test_20_unapproved_function(self):
        self.check(
            f"SELECT pg_sleep(1) FROM {SOURCE} LIMIT 10",
            False,
        )

    def test_21_missing_limit(self):
        self.check(
            f"SELECT quantity FROM {SOURCE}",
            False,
        )

    def test_22_excessive_limit(self):
        self.check(
            f"SELECT quantity FROM {SOURCE} LIMIT 10001",
            False,
        )

    def test_23_parameterised_limit(self):
        self.check(
            f"SELECT quantity FROM {SOURCE} LIMIT $1",
            False,
            (10,),
        )

    # Parameter validation

    def test_24_missing_parameters(self):
        self.check(MONTHLY_SQL, False)

    def test_25_extra_parameters(self):
        self.check(
            AGGREGATION_SQL,
            False,
            (100,),
        )

    def test_26_wrong_parameter_index(self):
        self.check(
            f"SELECT quantity FROM {SOURCE} "
            "WHERE transaction_id = $2 LIMIT 10",
            False,
            (100,),
        )

    # Mandatory scope

    def test_27_valid_scope(self):
        self.check(
            f"SELECT quantity FROM {SOURCE} "
            "WHERE transaction_type_nullable = 'SALE' "
            "LIMIT 10",
            True,
            policy=SCOPED_POLICY,
        )

    def test_28_missing_scope(self):
        self.check(
            f"SELECT quantity FROM {SOURCE} LIMIT 10",
            False,
            policy=SCOPED_POLICY,
        )

    def test_29_wrong_scope(self):
        self.check(
            f"SELECT quantity FROM {SOURCE} "
            "WHERE transaction_type_nullable = 'REFUND' "
            "LIMIT 10",
            False,
            policy=SCOPED_POLICY,
        )

    def test_30_scope_or_bypass(self):
        self.check(
            f"SELECT quantity FROM {SOURCE} "
            "WHERE transaction_type_nullable = 'SALE' "
            "OR 1 = 1 LIMIT 10",
            False,
            policy=SCOPED_POLICY,
        )

    def test_31_scope_and_filter(self):
        self.check(
            f"SELECT quantity FROM {SOURCE} "
            "WHERE transaction_type_nullable = 'SALE' "
            "AND quantity > 0 LIMIT 10",
            True,
            policy=SCOPED_POLICY,
        )

    def test_32_parameterised_scope(self):
        self.check(
            f"SELECT quantity FROM {SOURCE} "
            "WHERE transaction_type_nullable = $1 LIMIT 10",
            True,
            ("SALE",),
            SCOPED_POLICY,
        )

    # Unsupported MVP structures

    def test_33_union(self):
        self.check(
            f"SELECT quantity FROM {SOURCE} "
            f"UNION SELECT quantity FROM {SOURCE} LIMIT 10",
            True,
        )

    def test_34_subquery(self):
        self.check(
            f"SELECT quantity FROM "
            f"(SELECT quantity FROM {SOURCE}) a LIMIT 10",
            True,
        )

    def test_35_cte(self):
        self.check(
            f"WITH a AS (SELECT quantity FROM {SOURCE}) "
            "SELECT quantity FROM a LIMIT 10",
            True,
        )

    def test_36_join(self):
        self.check(
            f"SELECT a.quantity FROM {SOURCE} a "
            f"JOIN {SOURCE} b "
            "ON a.transaction_id = b.transaction_id LIMIT 10",
            True,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
