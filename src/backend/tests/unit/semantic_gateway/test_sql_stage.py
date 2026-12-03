"""End-to-end tests for the Stage 3 public interface."""

import unittest

from dataclasses import replace
from time import time
from unittest.mock import patch

import test_sql_identity_binding as identity_tests

from langflow.semantic_gateway.sql_config import (
    SQLValidationSettings,
)

from langflow.semantic_gateway.sql_freshness import (
    FreshnessEvidence,
)

from langflow.semantic_gateway.sql_stage import (
    TrustedSQLContext,
    validate_stage3,
    verify_stage3_for_execution,
)


class TestContextProvider:
    """Test-only trusted context provider."""

    def __init__(self, context):
        self.context = context

    def load_context(self, request, database_id):
        return self.context


class TestSQLStage(unittest.TestCase):

    def setUp(self):

        environment = patch.dict(
            "os.environ",
            {},
            clear=True,
        )

        environment.start()
        self.addCleanup(environment.stop)

        fixture = identity_tests.TestSQLIdentityBinding()
        fixture.setUp()

        self.request = fixture.request
        self.query = fixture.query
        self.metadata = fixture.metadata
        self.grant = fixture.grant

        self.settings = SQLValidationSettings()

        now = int(time())

        self.freshness = FreshnessEvidence(
            tenant_id=self.request.tenant_id,
            user_id=self.request.user_id,
            database_id=self.metadata.database_id,
            metadata_version=self.metadata.metadata_version,
            grant_id=self.grant.grant_id,
            grant_version=self.grant.grant_version,
            metadata_verified_at=now,
            authorization_verified_at=now,
        )

        self.context = TrustedSQLContext(
            tenant_id=self.request.tenant_id,
            user_id=self.request.user_id,
            database_id=self.metadata.database_id,
            metadata=self.metadata,
            authorization=self.grant,
            freshness=self.freshness,
        )

        self.provider = TestContextProvider(
            self.context
        )

    def validate(self, query=None, **kwargs):

        options = {
            "database_id": self.metadata.database_id,
            "context_provider": self.provider,
            "settings": self.settings,
        }

        options.update(kwargs)

        return validate_stage3(
            self.request,
            self.query if query is None else query,
            **options,
        )

    def verify(self, result, query=None, **kwargs):

        options = {
            "actual_database_id": self.metadata.database_id,
            "context_provider": self.provider,
            "settings": self.settings,
        }

        options.update(kwargs)

        return verify_stage3_for_execution(
            result,
            self.request,
            self.query if query is None else query,
            **options,
        )

    def assertRejected(self, result):

        self.assertFalse(result.passed)
        self.assertFalse(result.outcome.passed)
        self.assertTrue(result.outcome.errors)
        self.assertIsNone(result.approved_query)
        self.assertIsNone(result.approval)

    def test_01_valid_query_approved(self):

        result = self.validate()

        self.assertTrue(
            result.passed,
            result.outcome.errors,
        )

        self.assertEqual(
            result.approved_query,
            self.query,
        )

    def test_02_execution_verification(self):

        result = self.validate()

        outcome = self.verify(result)

        self.assertTrue(
            outcome.passed,
            outcome.errors,
        )

    def test_03_write_query_rejected(self):

        query = self.query.model_copy(
            update={
                "sql": "DELETE FROM sales.orders"
            }
        )

        self.assertRejected(self.validate(query))

    def test_04_unauthorized_column_rejected(self):

        query = self.query.model_copy(
            update={
                "sql": (
                    "SELECT private_notes "
                    "FROM sales.orders LIMIT 10"
                )
            }
        )

        self.assertRejected(self.validate(query))

    def test_05_unauthorized_table_rejected(self):

        query = self.query.model_copy(
            update={
                "sql": (
                    "SELECT amount "
                    "FROM sales.customers LIMIT 10"
                )
            }
        )

        self.assertRejected(self.validate(query))

    def test_06_modified_sql_rejected(self):

        result = self.validate()

        modified = self.query.model_copy(
            update={
                "sql": self.query.sql + " "
            }
        )

        self.assertFalse(
            self.verify(result, modified).passed
        )

    def test_07_wrong_database_rejected(self):

        result = self.validate()

        self.assertFalse(
            self.verify(
                result,
                actual_database_id="other-database",
            ).passed
        )

    def test_08_wrong_context_user_rejected(self):

        self.provider.context = replace(
            self.context,
            user_id="other-user",
        )

        self.assertRejected(self.validate())

    def test_09_wrong_context_tenant_rejected(self):

        self.provider.context = replace(
            self.context,
            tenant_id="other-tenant",
        )

        self.assertRejected(self.validate())

    def test_10_stale_metadata_rejected(self):

        evidence = self.freshness.model_copy(
            update={
                "metadata_verified_at": int(time()) - 301
            }
        )

        self.provider.context = replace(
            self.context,
            freshness=evidence,
        )

        self.assertRejected(self.validate())

    def test_11_stale_authorization_rejected(self):

        evidence = self.freshness.model_copy(
            update={
                "authorization_verified_at": int(time()) - 61
            }
        )

        self.provider.context = replace(
            self.context,
            freshness=evidence,
        )

        self.assertRejected(self.validate())

    def test_12_approval_expiry_bound_to_freshness(self):

        result = self.validate()

        self.assertTrue(result.passed)

        self.assertLessEqual(
            result.approval.expires_at,
            self.freshness.authorization_verified_at + 60,
        )

    def test_13_changed_grant_invalidates_approval(self):

        result = self.validate()

        grant = self.grant.model_copy(
            update={"grant_version": "v2"}
        )

        evidence = self.freshness.model_copy(
            update={"grant_version": "v2"}
        )

        self.provider.context = replace(
            self.context,
            authorization=grant,
            freshness=evidence,
        )

        self.assertFalse(self.verify(result).passed)

    def test_14_changed_metadata_invalidates_approval(self):

        result = self.validate()

        metadata = self.metadata.model_copy(
            update={"metadata_version": "metadata-v2"}
        )

        evidence = self.freshness.model_copy(
            update={"metadata_version": "metadata-v2"}
        )

        self.provider.context = replace(
            self.context,
            metadata=metadata,
            freshness=evidence,
        )

        self.assertFalse(self.verify(result).passed)

    def test_15_provider_failure_rejected(self):

        with patch.object(
            self.provider,
            "load_context",
            side_effect=RuntimeError("Provider unavailable"),
        ):

            self.assertRejected(self.validate())

    def test_16_provider_failure_at_execution(self):

        result = self.validate()

        with patch.object(
            self.provider,
            "load_context",
            side_effect=RuntimeError("Provider unavailable"),
        ):

            self.assertFalse(self.verify(result).passed)

    def test_17_audit_failure_rejected(self):

        with patch(
            "langflow.semantic_gateway.sql_stage.emit_audit_event",
            side_effect=RuntimeError("Audit unavailable"),
        ):

            result = self.validate()

        self.assertRejected(result)

        self.assertIn(
            "AUDIT_LOGGING_FAILED",
            result.outcome.errors,
        )

    def test_18_successful_audit_event(self):

        with patch(
            "langflow.semantic_gateway.sql_stage.emit_audit_event"
        ) as audit:

            result = self.validate()

        self.assertTrue(result.passed)

        audit.assert_called_once()

        self.assertTrue(
            audit.call_args.kwargs["outcome"].passed
        )

    def test_19_rejection_audit_event(self):

        query = self.query.model_copy(
            update={
                "sql": "DELETE FROM sales.orders"
            }
        )

        with patch(
            "langflow.semantic_gateway.sql_stage.emit_audit_event"
        ) as audit:

            result = self.validate(query)

        self.assertRejected(result)

        audit.assert_called_once()

        self.assertFalse(
            audit.call_args.kwargs["outcome"].passed
        )

    def test_20_expired_approval_rejected(self):

        result = self.validate()

        with patch(
            "langflow.semantic_gateway.sql_approval.time",
            return_value=result.approval.expires_at,
        ):

            self.assertFalse(self.verify(result).passed)

    def test_21_changed_settings_invalidates_approval(self):

        result = self.validate()

        settings = SQLValidationSettings(
            max_joins=5
        )

        self.assertFalse(
            self.verify(
                result,
                settings=settings,
            ).passed
        )

    def test_22_rejected_result_cannot_execute(self):

        query = self.query.model_copy(
            update={
                "sql": "DELETE FROM sales.orders"
            }
        )

        result = self.validate(query)

        self.assertFalse(
            self.verify(result, query).passed
        )

    def test_23_missing_context_rejected(self):

        self.provider.context = None

        self.assertRejected(self.validate())

    def test_24_trace_mismatch_rejected(self):

        query = self.query.model_copy(
            update={
                "trace_id": "different-trace"
            }
        )

        self.assertRejected(self.validate(query))


if __name__ == "__main__":
    unittest.main()
