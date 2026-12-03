"""Authorization and identity isolation regression tests."""

import unittest

from pydantic import ValidationError

from langflow.semantic_gateway.contracts import (
    GatewayRequest,
    CompiledQuery,
)

from langflow.semantic_gateway.sql_policy_builder import (
    MetadataTable,
    ValidatedMetadata,
    TableGrant,
    AuthorizationGrant,
    PolicyBuildError,
    build_sql_policy,
)

from langflow.semantic_gateway.sql_approval import (
    approve_sql,
    verify_approval,
)


class TestSQLIdentityBinding(unittest.TestCase):

    def setUp(self):

        self.request = GatewayRequest(
            trace_id="trace-001",
            tenant_id="tenant-001",
            user_id="user-001",
            question="Calculate total sales",
        )

        self.metadata = ValidatedMetadata(
            tenant_id="tenant-001",
            database_id="database-001",
            metadata_version="metadata-v1",
            tables=(
                MetadataTable(
                    schema_name="sales",
                    table_name="orders",
                    columns=frozenset({
                        "amount",
                        "order_id",
                        "tenant_id",
                        "private_notes",
                    }),
                ),
            ),
        )

        self.grant = AuthorizationGrant(
            grant_id="grant-001",
            grant_version="v1",
            tenant_id="tenant-001",
            user_id="user-001",
            database_id="database-001",
            tables=(
                TableGrant(
                    schema_name="sales",
                    table_name="orders",
                    allowed_columns=frozenset({
                        "amount",
                        "order_id",
                    }),
                ),
            ),
            scope_mode="unrestricted_approved",
        )

        self.policy = build_sql_policy(
            self.request,
            self.metadata,
            self.grant,
        )

        self.query = CompiledQuery(
            trace_id=self.request.trace_id,
            sql=(
                "SELECT SUM(amount) "
                "FROM sales.orders LIMIT 100"
            ),
        )

    def test_01_complete_identity_binding(self):

        self.assertTrue(self.policy.identity_bound)
        self.assertEqual(self.policy.user_id, "user-001")
        self.assertEqual(
            self.policy.database_id,
            "database-001",
        )
        self.assertEqual(
            self.policy.grant_id,
            "grant-001",
        )
        self.assertEqual(
            self.policy.grant_version,
            "v1",
        )
        self.assertEqual(
            self.policy.metadata_version,
            "metadata-v1",
        )

    def test_02_authorized_user_approved(self):

        outcome, approval = approve_sql(
            self.request,
            self.query,
            self.policy,
        )

        self.assertTrue(outcome.passed)
        self.assertIsNotNone(approval)

        self.assertTrue(
            verify_approval(
                approval,
                self.request,
                self.query,
                self.policy,
            )
        )

    def test_03_other_user_cannot_reuse_policy(self):

        request = self.request.model_copy(
            update={"user_id": "user-002"}
        )

        outcome, approval = approve_sql(
            request,
            self.query,
            self.policy,
        )

        self.assertFalse(outcome.passed)
        self.assertIsNone(approval)
        self.assertIn(
            "POLICY_USER_MISMATCH",
            outcome.errors,
        )

    def test_04_other_tenant_cannot_reuse_policy(self):

        request = self.request.model_copy(
            update={"tenant_id": "tenant-002"}
        )

        outcome, approval = approve_sql(
            request,
            self.query,
            self.policy,
        )

        self.assertFalse(outcome.passed)
        self.assertIsNone(approval)

    def test_05_wrong_user_grant_rejected(self):

        grant = self.grant.model_copy(
            update={"user_id": "user-002"}
        )

        with self.assertRaisesRegex(
            PolicyBuildError,
            "AUTHORIZATION_USER_MISMATCH",
        ):
            build_sql_policy(
                self.request,
                self.metadata,
                grant,
            )

    def test_06_wrong_database_grant_rejected(self):

        grant = self.grant.model_copy(
            update={"database_id": "database-002"}
        )

        with self.assertRaisesRegex(
            PolicyBuildError,
            "AUTHORIZATION_DATABASE_MISMATCH",
        ):
            build_sql_policy(
                self.request,
                self.metadata,
                grant,
            )

    def test_07_wrong_metadata_tenant_rejected(self):

        metadata = self.metadata.model_copy(
            update={"tenant_id": "tenant-002"}
        )

        with self.assertRaisesRegex(
            PolicyBuildError,
            "METADATA_TENANT_MISMATCH",
        ):
            build_sql_policy(
                self.request,
                metadata,
                self.grant,
            )

    def test_08_wrong_grant_tenant_rejected(self):

        grant = self.grant.model_copy(
            update={"tenant_id": "tenant-002"}
        )

        with self.assertRaisesRegex(
            PolicyBuildError,
            "METADATA_TENANT_MISMATCH",
        ):
            build_sql_policy(
                self.request,
                self.metadata,
                grant,
            )

    def test_09_ungranted_physical_column_rejected(self):

        query = self.query.model_copy(
            update={
                "sql": (
                    "SELECT private_notes "
                    "FROM sales.orders LIMIT 100"
                )
            }
        )

        outcome, approval = approve_sql(
            self.request,
            query,
            self.policy,
        )

        self.assertFalse(outcome.passed)
        self.assertIsNone(approval)

    def test_10_nonexistent_granted_column_rejected(self):

        table = TableGrant(
            schema_name="sales",
            table_name="orders",
            allowed_columns=frozenset({
                "nonexistent_column",
            }),
        )

        grant = self.grant.model_copy(
            update={"tables": (table,)}
        )

        with self.assertRaisesRegex(
            PolicyBuildError,
            "GRANTED_COLUMN_NOT_IN_METADATA",
        ):
            build_sql_policy(
                self.request,
                self.metadata,
                grant,
            )

    def test_11_nonexistent_granted_table_rejected(self):

        table = TableGrant(
            schema_name="sales",
            table_name="nonexistent_table",
            allowed_columns=frozenset({"amount"}),
        )

        grant = self.grant.model_copy(
            update={"tables": (table,)}
        )

        with self.assertRaisesRegex(
            PolicyBuildError,
            "GRANTED_TABLE_NOT_IN_METADATA",
        ):
            build_sql_policy(
                self.request,
                self.metadata,
                grant,
            )

    def test_12_partial_identity_binding_rejected(self):

        payload = self.policy.model_dump(
            mode="python"
        )

        payload["database_id"] = None

        with self.assertRaises(ValidationError):
            type(self.policy).model_validate(payload)

    def test_13_grant_version_change_invalidates_approval(self):

        outcome, approval = approve_sql(
            self.request,
            self.query,
            self.policy,
        )

        self.assertTrue(outcome.passed)

        grant = self.grant.model_copy(
            update={"grant_version": "v2"}
        )

        new_policy = build_sql_policy(
            self.request,
            self.metadata,
            grant,
        )

        self.assertNotEqual(
            self.policy.policy_id,
            new_policy.policy_id,
        )

        self.assertFalse(
            verify_approval(
                approval,
                self.request,
                self.query,
                new_policy,
            )
        )

    def test_14_metadata_version_change_invalidates_approval(self):

        outcome, approval = approve_sql(
            self.request,
            self.query,
            self.policy,
        )

        self.assertTrue(outcome.passed)

        metadata = self.metadata.model_copy(
            update={"metadata_version": "metadata-v2"}
        )

        new_policy = build_sql_policy(
            self.request,
            metadata,
            self.grant,
        )

        self.assertFalse(
            verify_approval(
                approval,
                self.request,
                self.query,
                new_policy,
            )
        )

    def test_15_database_change_invalidates_approval(self):

        outcome, approval = approve_sql(
            self.request,
            self.query,
            self.policy,
        )

        self.assertTrue(outcome.passed)

        metadata = self.metadata.model_copy(
            update={"database_id": "database-002"}
        )

        grant = self.grant.model_copy(
            update={"database_id": "database-002"}
        )

        new_policy = build_sql_policy(
            self.request,
            metadata,
            grant,
        )

        self.assertFalse(
            verify_approval(
                approval,
                self.request,
                self.query,
                new_policy,
            )
        )

    def test_16_missing_authorization_rejected(self):

        with self.assertRaisesRegex(
            PolicyBuildError,
            "AUTHORIZATION_GRANT_REQUIRED",
        ):
            build_sql_policy(
                self.request,
                self.metadata,
                None,
            )

    def test_17_missing_metadata_rejected(self):

        with self.assertRaisesRegex(
            PolicyBuildError,
            "VALIDATED_METADATA_REQUIRED",
        ):
            build_sql_policy(
                self.request,
                None,
                self.grant,
            )

    def test_18_policy_generation_deterministic(self):

        new_policy = build_sql_policy(
            self.request,
            self.metadata,
            self.grant,
        )

        self.assertEqual(
            self.policy.policy_id,
            new_policy.policy_id,
        )

        self.assertEqual(
            self.policy,
            new_policy,
        )


if __name__ == "__main__":
    unittest.main()
