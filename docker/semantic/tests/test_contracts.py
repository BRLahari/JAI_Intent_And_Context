import unittest
from pydantic import ValidationError
from langflow.semantic_gateway.contracts import GatewayRequest, Intent, CompiledQuery, ValidationOutcome, GatewayResult

class ContractsTest(unittest.TestCase):
    def test_request(self):
        self.assertEqual(GatewayRequest(trace_id="t", tenant_id="tenant", user_id="u", question="margin").trace_id, "t")
        with self.assertRaises(ValidationError):
            GatewayRequest(trace_id="t", tenant_id="", user_id="u", question="margin")
    def test_dates(self):
        with self.assertRaises(ValidationError):
            Intent(measures=["margin"], date_from="2026-11-30", date_to="2026-11-01")
    def test_validation(self):
        with self.assertRaises(ValidationError):
            ValidationOutcome(passed=False)
    def test_success_requires_validation(self):
        with self.assertRaises(ValidationError):
            GatewayResult(trace_id="t", status="success")
        ok=ValidationOutcome(passed=True)
        self.assertEqual(GatewayResult(trace_id="t", status="success", sql_validation=ok, result_validation=ok, columns=["margin"], rows=[[5]]).status,"success")
    def test_failure_hides_rows(self):
        with self.assertRaises(ValidationError):
            GatewayResult(trace_id="t", status="error", errors=["failed"], rows=[[1]])
    def test_query(self):
        self.assertEqual(CompiledQuery(trace_id="t", sql="select 1").dialect,"postgres")
