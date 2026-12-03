"""Audit logging tests for JAI Stage 3."""

import json
import unittest

from unittest.mock import patch

from langflow.semantic_gateway.contracts import (
    GatewayRequest,
    CompiledQuery,
)
from langflow.semantic_gateway.sql_audit import (
    validate_and_approve,
)

from test_sql_complex import POLICY


LOGGER = "jai.semantic_gateway.sql_validation"


class TestSQLAudit(unittest.TestCase):

    def setUp(self):
        self.request = GatewayRequest(
            trace_id="audit-test",
            tenant_id=POLICY.tenant_id,
            user_id="private-user-identifier",
            question="private-question-content",
        )

        self.query = CompiledQuery(
            trace_id=self.request.trace_id,
            sql="""
                SELECT quantity
                FROM sales.orders
                WHERE order_id = $1
                LIMIT 100
            """,
            parameters=("private-parameter-value",),
        )

    def capture(self, query=None, request=None):

        with self.assertLogs(
            LOGGER,
            level="INFO",
        ) as logs:

            outcome, approval = validate_and_approve(
                request or self.request,
                query or self.query,
                POLICY,
            )

        event = json.loads(
            logs.records[-1].getMessage()
        )

        return outcome, approval, event

    def test_01_approved_event(self):

        outcome, approval, event = self.capture()

        self.assertTrue(outcome.passed)
        self.assertIsNotNone(approval)
        self.assertEqual(event["status"], "approved")
        self.assertTrue(event["approval_issued"])
        self.assertEqual(event["error_codes"], [])

    def test_02_rejected_event(self):

        query = self.query.model_copy(
            update={
                "sql": "DROP TABLE sales.orders",
                "parameters": (),
            }
        )

        outcome, approval, event = self.capture(
            query=query
        )

        self.assertFalse(outcome.passed)
        self.assertIsNone(approval)
        self.assertEqual(event["status"], "rejected")
        self.assertFalse(event["approval_issued"])
        self.assertTrue(event["error_codes"])

    def test_03_trace_id(self):

        _, _, event = self.capture()

        self.assertEqual(
            event["trace_id"],
            self.request.trace_id,
        )

    def test_04_tenant_id(self):

        _, _, event = self.capture()

        self.assertEqual(
            event["tenant_id"],
            POLICY.tenant_id,
        )

    def test_05_policy_id(self):

        _, _, event = self.capture()

        self.assertEqual(
            event["policy_id"],
            POLICY.policy_id,
        )

    def test_06_duration(self):

        _, _, event = self.capture()

        self.assertIsInstance(
            event["duration_ms"],
            (float, int),
        )

        self.assertGreaterEqual(
            event["duration_ms"],
            0,
        )

    def test_07_sensitive_data_not_logged(self):

        _, _, event = self.capture()

        payload = json.dumps(event)

        for secret in (
            "private-parameter-value",
            "private-user-identifier",
            "private-question-content",
            "SELECT quantity",
        ):
            self.assertNotIn(secret, payload)

    def test_08_error_details_redacted(self):

        query = self.query.model_copy(
            update={
                "sql": """
                    SELECT private_column_name
                    FROM sales.orders
                    LIMIT 100
                """,
                "parameters": (),
            }
        )

        outcome, _, event = self.capture(query=query)

        self.assertFalse(outcome.passed)

        self.assertNotIn(
            "private_column_name",
            json.dumps(event),
        )

        self.assertIn(
            "COLUMN_NOT_ALLOWED",
            event["error_codes"],
        )

    def test_09_logging_failure(self):

        with patch(
            "langflow.semantic_gateway.sql_audit.emit_audit_event",
            side_effect=RuntimeError("Logging failed"),
        ):

            outcome, approval = validate_and_approve(
                self.request,
                self.query,
                POLICY,
            )

        self.assertFalse(outcome.passed)
        self.assertIsNone(approval)

        self.assertIn(
            "AUDIT_LOGGING_FAILED",
            outcome.errors,
        )

    def test_10_internal_approval_failure(self):

        with patch(
            "langflow.semantic_gateway.sql_audit.approve_sql",
            side_effect=RuntimeError("Internal failure"),
        ):

            outcome, approval, event = self.capture()

        self.assertFalse(outcome.passed)
        self.assertIsNone(approval)

        self.assertIn(
            "INTERNAL_APPROVAL_ERROR",
            event["error_codes"],
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
