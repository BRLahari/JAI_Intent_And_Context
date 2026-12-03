"""SQL approval binding tests for JAI Stage 3."""

import unittest

from langflow.semantic_gateway.contracts import (
    GatewayRequest,
    CompiledQuery,
)
from langflow.semantic_gateway.sql_approval import (
    approve_sql,
    verify_approval,
    policy_fingerprint,
)
from test_sql_complex import POLICY


class TestSQLApproval(unittest.TestCase):

    def setUp(self):

        self.policy = POLICY

        self.request = GatewayRequest(
            trace_id="approval-test",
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
        request=None,
        query=None,
        policy=None,
        approval=None,
    ):
        return verify_approval(
            approval or self.approval,
            request or self.request,
            query or self.query,
            policy or self.policy,
        )

    def test_01_valid_approval(self):
        self.assertTrue(self.verify())

    def test_02_sql_tampering(self):
        query = self.query.model_copy(
            update={
                "sql": """
                    SELECT quantity
                    FROM sales.orders
                    LIMIT 100
                """
            }
        )
        self.assertFalse(self.verify(query=query))

    def test_03_parameter_tampering(self):
        query = self.query.model_copy(
            update={"parameters": (200,)}
        )
        self.assertFalse(self.verify(query=query))

    def test_04_parameter_type_tampering(self):
        query = self.query.model_copy(
            update={"parameters": ("100",)}
        )
        self.assertFalse(self.verify(query=query))

    def test_05_tenant_tampering(self):
        request = self.request.model_copy(
            update={"tenant_id": "another-tenant"}
        )
        self.assertFalse(self.verify(request=request))

    def test_06_user_tampering(self):
        request = self.request.model_copy(
            update={"user_id": "another-user"}
        )
        self.assertFalse(self.verify(request=request))

    def test_07_request_trace_tampering(self):
        request = self.request.model_copy(
            update={"trace_id": "another-trace"}
        )
        self.assertFalse(self.verify(request=request))

    def test_08_query_trace_tampering(self):
        query = self.query.model_copy(
            update={"trace_id": "another-trace"}
        )
        self.assertFalse(self.verify(query=query))

    def test_09_policy_change(self):
        policy = self.policy.model_copy(
            update={"max_rows": 500}
        )
        self.assertFalse(self.verify(policy=policy))

    def test_10_policy_id_change(self):
        policy = self.policy.model_copy(
            update={"policy_id": "different-policy"}
        )
        self.assertFalse(self.verify(policy=policy))

    def test_11_reject_invalid_sql(self):
        query = self.query.model_copy(
            update={
                "sql": "DROP TABLE sales.orders",
                "parameters": (),
            }
        )

        outcome, approval = approve_sql(
            self.request,
            query,
            self.policy,
        )

        self.assertFalse(outcome.passed)
        self.assertIsNone(approval)

    def test_12_reject_tenant_mismatch(self):
        request = self.request.model_copy(
            update={"tenant_id": "another-tenant"}
        )

        outcome, approval = approve_sql(
            request,
            self.query,
            self.policy,
        )

        self.assertFalse(outcome.passed)
        self.assertIn(
            "TENANT_ID_MISMATCH",
            outcome.errors,
        )
        self.assertIsNone(approval)

    def test_13_reject_trace_mismatch(self):
        query = self.query.model_copy(
            update={"trace_id": "another-trace"}
        )

        outcome, approval = approve_sql(
            self.request,
            query,
            self.policy,
        )

        self.assertFalse(outcome.passed)
        self.assertIn(
            "TRACE_ID_MISMATCH",
            outcome.errors,
        )
        self.assertIsNone(approval)

    def test_14_deterministic_policy_fingerprint(self):
        self.assertEqual(
            policy_fingerprint(self.policy),
            policy_fingerprint(
                self.policy.model_copy(deep=True)
            ),
        )

    def test_15_approval_fingerprint_tampering(self):
        approval = self.approval.model_copy(
            update={
                "query_fingerprint": "0" * 64
            }
        )
        self.assertFalse(
            self.verify(approval=approval)
        )

    def test_16_database_scope_requires_verification(self):
        policy = self.policy.model_copy(
            update={"scope_mode": "database_enforced"}
        )

        outcome, approval = approve_sql(
            self.request,
            self.query,
            policy,
        )

        self.assertFalse(outcome.passed)
        self.assertIn(
            "DATABASE_SCOPE_VERIFICATION_REQUIRED",
            outcome.errors,
        )
        self.assertIsNone(approval)


if __name__ == "__main__":
    unittest.main(verbosity=2)
