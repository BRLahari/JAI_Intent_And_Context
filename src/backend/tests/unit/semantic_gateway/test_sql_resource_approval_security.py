"""Resource limits and authenticated approval tests."""

import unittest

from unittest.mock import patch

from langflow.semantic_gateway.contracts import (
    CompiledQuery,
    GatewayRequest,
)

from langflow.semantic_gateway.sql_policy import SQLPolicy

from langflow.semantic_gateway.sql_validator import validate_sql

from langflow.semantic_gateway.sql_approval import (
    approve_sql,
    verify_approval,
    query_fingerprint,
    policy_fingerprint,
    request_fingerprint,
)

from test_sql_complex import POLICY


class TestResourceSecurity(unittest.TestCase):

    def check(self, sql, expected, error=None, **limits):

        policy = SQLPolicy.model_validate({
            **POLICY.model_dump(),
            **limits,
        })

        query = CompiledQuery(
            trace_id="resource-security-test",
            sql=sql,
        )

        result = validate_sql(query, policy)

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

        if error:
            self.assertIn(error, result.errors)

    def test_01_normal_query(self):
        self.check(
            "SELECT quantity FROM sales.orders LIMIT 100",
            True,
        )

    def test_02_sql_byte_boundary(self):

        sql = "SELECT quantity FROM sales.orders LIMIT 100"

        self.check(
            sql,
            True,
            max_sql_length=len(sql.encode("utf-8")),
        )

    def test_03_sql_byte_overflow(self):

        sql = "SELECT quantity FROM sales.orders LIMIT 100"

        self.check(
            sql,
            False,
            "SQL_LENGTH_EXCEEDED",
            max_sql_length=len(sql.encode("utf-8")) - 1,
        )

    def test_04_multibyte_sql(self):

        sql = "SELECT 'தமிழ்' FROM sales.orders LIMIT 100"

        self.check(
            sql,
            False,
            "SQL_LENGTH_EXCEEDED",
            max_sql_length=len(sql),
        )

    def test_05_sql_null_byte(self):
        self.check(
            "SELECT quantity FROM sales.orders LIMIT 100\x00",
            False,
            "INVALID_SQL_NULL_BYTE",
        )

    def test_06_invalid_encoding(self):

        from pydantic import ValidationError

        from langflow.semantic_gateway.sql_resource_security import (
            validate_sql_payload,
        )

        sql = "SELECT '\ud800' FROM sales.orders LIMIT 100"

        # Layer 1: shared contract rejects malformed Unicode.
        with self.assertRaises(ValidationError):
            CompiledQuery(
                trace_id="invalid-encoding-test",
                sql=sql,
            )

        # Layer 2: resource validator independently rejects it.
        self.assertEqual(
            validate_sql_payload(sql, POLICY),
            ("INVALID_SQL_ENCODING",),
        )


    def test_07_ast_node_limit(self):
        self.check(
            "SELECT quantity FROM sales.orders LIMIT 100",
            False,
            "AST_COMPLEXITY_LIMIT_EXCEEDED",
            max_ast_nodes=5,
        )

    def test_08_ast_depth_limit(self):

        expression = "(" * 20 + "quantity" + ")" * 20

        self.check(
            f"SELECT {expression} FROM sales.orders LIMIT 100",
            False,
            "AST_DEPTH_LIMIT_EXCEEDED",
            max_ast_depth=10,
        )

    def test_09_select_count_limit(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE p.product_id = o.product_id
            )
            LIMIT 100
        """, False,
            "SELECT_COUNT_LIMIT_EXCEEDED",
            max_selects=1,
        )

    def test_10_join_count_limit(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            JOIN sales.products p
                ON o.product_id = p.product_id
            LIMIT 100
        """, False,
            "JOIN_COUNT_LIMIT_EXCEEDED",
            max_joins=0,
        )

    def test_11_cte_count_limit(self):
        self.check("""
            WITH result AS (
                SELECT quantity
                FROM sales.orders
            )
            SELECT quantity
            FROM result
            LIMIT 100
        """, False,
            "CTE_COUNT_LIMIT_EXCEEDED",
            max_ctes=0,
        )

    def test_12_subquery_count_limit(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            WHERE EXISTS (
                SELECT 1
                FROM sales.products p
                WHERE p.product_id = o.product_id
            )
            LIMIT 100
        """, False,
            "SUBQUERY_COUNT_LIMIT_EXCEEDED",
            max_subqueries=0,
        )

    def test_13_set_operation_limit(self):
        self.check("""
            SELECT quantity FROM sales.orders
            UNION ALL
            SELECT quantity FROM sales.orders
            LIMIT 100
        """, False,
            "SET_OPERATION_LIMIT_EXCEEDED",
            max_set_operations=0,
        )

    def test_14_allowed_join_boundary(self):
        self.check("""
            SELECT o.quantity
            FROM sales.orders o
            JOIN sales.products p
                ON o.product_id = p.product_id
            LIMIT 100
        """, True, max_joins=1)

    def test_15_allowed_cte_boundary(self):
        self.check("""
            WITH result AS (
                SELECT quantity
                FROM sales.orders
            )
            SELECT quantity
            FROM result
            LIMIT 100
        """, True, max_ctes=1)


class TestAuthenticatedApproval(unittest.TestCase):

    def setUp(self):

        self.policy = POLICY

        self.request = GatewayRequest(
            trace_id="authenticated-approval-test",
            tenant_id=POLICY.tenant_id,
            user_id="test-user",
            question="Show order quantities",
        )

        self.query = CompiledQuery(
            trace_id=self.request.trace_id,
            sql="""
                SELECT quantity
                FROM sales.orders
                WHERE order_id = $1
                LIMIT 100
            """,
            parameters=(100,),
        )

        outcome, self.approval = approve_sql(
            self.request,
            self.query,
            self.policy,
        )

        self.assertTrue(
            outcome.passed,
            str(outcome.errors),
        )

        self.assertIsNotNone(self.approval)

    def verify(
        self,
        approval=None,
        request=None,
        query=None,
        policy=None,
    ):

        return verify_approval(
            approval if approval is not None else self.approval,
            request if request is not None else self.request,
            query if query is not None else self.query,
            policy if policy is not None else self.policy,
        )

    def test_16_valid_signature(self):
        self.assertTrue(self.verify())

    def test_17_signature_tampering(self):

        approval = self.approval.model_copy(
            update={"signature": "0" * 64}
        )

        self.assertFalse(
            self.verify(approval=approval)
        )

    def test_18_recomputed_query_fingerprint(self):

        query = self.query.model_copy(
            update={"parameters": (200,)}
        )

        approval = self.approval.model_copy(
            update={
                "query_fingerprint":
                    query_fingerprint(query)
            }
        )

        self.assertFalse(
            self.verify(
                approval=approval,
                query=query,
            )
        )

    def test_19_recomputed_policy_fingerprint(self):

        policy = self.policy.model_copy(
            update={"max_rows": 500}
        )

        approval = self.approval.model_copy(
            update={
                "policy_fingerprint":
                    policy_fingerprint(policy)
            }
        )

        self.assertFalse(
            self.verify(
                approval=approval,
                policy=policy,
            )
        )

    def test_20_forged_unauthorized_sql(self):

        query = self.query.model_copy(
            update={
                "sql": "DROP TABLE sales.orders",
                "parameters": (),
            }
        )

        approval = self.approval.model_copy(
            update={
                "query_fingerprint":
                    query_fingerprint(query)
            }
        )

        self.assertFalse(
            self.verify(
                approval=approval,
                query=query,
            )
        )

    def test_21_request_question_changed(self):

        request = self.request.model_copy(
            update={
                "question": "A different question"
            }
        )

        self.assertFalse(
            self.verify(request=request)
        )

    def test_22_recomputed_request_fingerprint(self):

        request = self.request.model_copy(
            update={
                "question": "A different question"
            }
        )

        approval = self.approval.model_copy(
            update={
                "request_fingerprint":
                    request_fingerprint(request)
            }
        )

        self.assertFalse(
            self.verify(
                approval=approval,
                request=request,
            )
        )

    def test_23_expired_approval(self):

        with patch(
            "langflow.semantic_gateway.sql_approval.time",
            return_value=self.approval.expires_at + 1,
        ):
            self.assertFalse(self.verify())

    def test_24_exact_expiration_boundary(self):

        with patch(
            "langflow.semantic_gateway.sql_approval.time",
            return_value=self.approval.expires_at,
        ):
            self.assertFalse(self.verify())

    def test_25_before_expiration(self):

        with patch(
            "langflow.semantic_gateway.sql_approval.time",
            return_value=self.approval.expires_at - 1,
        ):
            self.assertTrue(self.verify())

    def test_26_before_issue_time(self):

        with patch(
            "langflow.semantic_gateway.sql_approval.time",
            return_value=self.approval.issued_at - 1,
        ):
            self.assertFalse(self.verify())

    def test_27_expiration_tampering(self):

        approval = self.approval.model_copy(
            update={
                "expires_at":
                    self.approval.expires_at + 3600
            }
        )

        self.assertFalse(
            self.verify(approval=approval)
        )

    def test_28_approval_id_tampering(self):

        approval = self.approval.model_copy(
            update={"approval_id": "forged-id"}
        )

        self.assertFalse(
            self.verify(approval=approval)
        )

    def test_29_signing_key_changed(self):

        with patch(
            "langflow.semantic_gateway.sql_approval._APPROVAL_KEY",
            b"x" * 32,
        ):
            self.assertFalse(self.verify())

    def test_30_unique_approval_ids(self):

        outcome, second = approve_sql(
            self.request,
            self.query,
            self.policy,
        )

        self.assertTrue(outcome.passed)

        self.assertNotEqual(
            self.approval.approval_id,
            second.approval_id,
        )

        self.assertTrue(
            self.verify(approval=second)
        )

    def test_31_custom_approval_ttl(self):

        policy = self.policy.model_copy(
            update={"approval_ttl_seconds": 10}
        )

        outcome, approval = approve_sql(
            self.request,
            self.query,
            policy,
        )

        self.assertTrue(outcome.passed)

        self.assertEqual(
            approval.expires_at - approval.issued_at,
            10,
        )

        self.assertTrue(
            self.verify(
                approval=approval,
                policy=policy,
            )
        )

    def test_32_invalid_approval_object(self):

        self.assertFalse(
            self.verify(approval={})
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
