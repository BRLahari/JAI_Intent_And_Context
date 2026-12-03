"""Metadata and authorization freshness regression tests."""

import unittest

from unittest.mock import patch

from langflow.semantic_gateway.sql_policy import (
    SQLPolicy,
    TablePolicy,
)

from langflow.semantic_gateway.sql_freshness import (
    FreshnessConfig,
    FreshnessEvidence,
    FreshnessError,
    validate_freshness,
    freshness_remaining_seconds,
)


class TestSQLFreshness(unittest.TestCase):

    def setUp(self):

        self.now = 1800000000

        self.clock_patcher = patch(
            "langflow.semantic_gateway.sql_freshness.time",
            return_value=self.now,
        )

        self.clock = self.clock_patcher.start()
        self.addCleanup(self.clock_patcher.stop)

        self.config = FreshnessConfig()

        self.policy = SQLPolicy(
            policy_id="policy-001",
            tenant_id="tenant-001",
            user_id="user-001",
            database_id="database-001",
            grant_id="grant-001",
            grant_version="v1",
            metadata_version="metadata-v1",
            allowed_tables=(
                TablePolicy(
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

        self.evidence = FreshnessEvidence(
            tenant_id="tenant-001",
            user_id="user-001",
            database_id="database-001",
            grant_id="grant-001",
            grant_version="v1",
            metadata_version="metadata-v1",
            metadata_verified_at=self.now - 10,
            authorization_verified_at=self.now - 10,
        )

    def assert_rejected(self, updates, error):

        evidence = self.evidence.model_copy(
            update=updates
        )

        with self.assertRaisesRegex(
            FreshnessError,
            error,
        ):
            validate_freshness(
                self.policy,
                evidence,
                self.config,
            )

    def test_01_valid_freshness(self):

        validate_freshness(
            self.policy,
            self.evidence,
            self.config,
        )

    def test_02_missing_evidence(self):

        with self.assertRaisesRegex(
            FreshnessError,
            "FRESHNESS_EVIDENCE_REQUIRED",
        ):
            validate_freshness(
                self.policy,
                None,
                self.config,
            )

    def test_03_missing_configuration(self):

        with self.assertRaisesRegex(
            FreshnessError,
            "FRESHNESS_CONFIG_REQUIRED",
        ):
            validate_freshness(
                self.policy,
                self.evidence,
                None,
            )

    def test_04_missing_policy(self):

        with self.assertRaisesRegex(
            FreshnessError,
            "SQL_POLICY_REQUIRED",
        ):
            validate_freshness(
                None,
                self.evidence,
                self.config,
            )

    def test_05_unbound_policy(self):

        policy = self.policy.model_copy(
            update={
                "user_id": None,
                "database_id": None,
                "grant_id": None,
                "grant_version": None,
                "metadata_version": None,
            }
        )

        with self.assertRaisesRegex(
            FreshnessError,
            "BOUND_POLICY_REQUIRED",
        ):
            validate_freshness(
                policy,
                self.evidence,
                self.config,
            )

    def test_06_tenant_mismatch(self):

        self.assert_rejected(
            {"tenant_id": "tenant-002"},
            "FRESHNESS_TENANT_MISMATCH",
        )

    def test_07_user_mismatch(self):

        self.assert_rejected(
            {"user_id": "user-002"},
            "FRESHNESS_USER_MISMATCH",
        )

    def test_08_database_mismatch(self):

        self.assert_rejected(
            {"database_id": "database-002"},
            "FRESHNESS_DATABASE_MISMATCH",
        )

    def test_09_metadata_version_mismatch(self):

        self.assert_rejected(
            {"metadata_version": "metadata-v2"},
            "METADATA_VERSION_MISMATCH",
        )

    def test_10_grant_id_mismatch(self):

        self.assert_rejected(
            {"grant_id": "grant-002"},
            "AUTHORIZATION_GRANT_MISMATCH",
        )

    def test_11_grant_version_mismatch(self):

        self.assert_rejected(
            {"grant_version": "v2"},
            "AUTHORIZATION_VERSION_MISMATCH",
        )

    def test_12_stale_metadata(self):

        self.assert_rejected(
            {
                "metadata_verified_at":
                    self.now - 301,
            },
            "METADATA_STALE",
        )

    def test_13_stale_authorization(self):

        self.assert_rejected(
            {
                "authorization_verified_at":
                    self.now - 61,
            },
            "AUTHORIZATION_STALE",
        )

    def test_14_metadata_expiry_boundary(self):

        self.assert_rejected(
            {
                "metadata_verified_at":
                    self.now - 300,
            },
            "METADATA_STALE",
        )

    def test_15_authorization_expiry_boundary(self):

        self.assert_rejected(
            {
                "authorization_verified_at":
                    self.now - 60,
            },
            "AUTHORIZATION_STALE",
        )

    def test_16_future_metadata_timestamp(self):

        self.assert_rejected(
            {
                "metadata_verified_at":
                    self.now + 6,
            },
            "METADATA_TIMESTAMP_IN_FUTURE",
        )

    def test_17_future_authorization_timestamp(self):

        self.assert_rejected(
            {
                "authorization_verified_at":
                    self.now + 6,
            },
            "AUTHORIZATION_TIMESTAMP_IN_FUTURE",
        )

    def test_18_permitted_clock_skew(self):

        evidence = self.evidence.model_copy(
            update={
                "metadata_verified_at":
                    self.now + 5,
                "authorization_verified_at":
                    self.now + 5,
            }
        )

        validate_freshness(
            self.policy,
            evidence,
            self.config,
        )

    def test_19_zero_timestamp(self):

        self.assert_rejected(
            {"metadata_verified_at": 0},
            "INVALID_FRESHNESS_INPUT",
        )

    def test_20_negative_timestamp(self):

        self.assert_rejected(
            {"authorization_verified_at": -1},
            "INVALID_FRESHNESS_INPUT",
        )

    def test_21_string_timestamp(self):

        self.assert_rejected(
            {
                "metadata_verified_at":
                    str(self.now),
            },
            "INVALID_FRESHNESS_INPUT",
        )

    def test_22_boolean_timestamp(self):

        self.assert_rejected(
            {"authorization_verified_at": True},
            "INVALID_FRESHNESS_INPUT",
        )

    def test_23_invalid_configuration(self):

        config = self.config.model_copy(
            update={
                "max_metadata_age_seconds": 0,
            }
        )

        with self.assertRaisesRegex(
            FreshnessError,
            "INVALID_FRESHNESS_INPUT",
        ):
            validate_freshness(
                self.policy,
                self.evidence,
                config,
            )

    def test_24_authorization_limits_approval(self):

        remaining = freshness_remaining_seconds(
            self.policy,
            self.evidence,
            self.config,
        )

        self.assertEqual(remaining, 50)

    def test_25_metadata_limits_approval(self):

        evidence = self.evidence.model_copy(
            update={
                "metadata_verified_at":
                    self.now - 290,
            }
        )

        remaining = freshness_remaining_seconds(
            self.policy,
            evidence,
            self.config,
        )

        self.assertEqual(remaining, 10)

    def test_26_policy_ttl_limits_approval(self):

        policy = self.policy.model_copy(
            update={"approval_ttl_seconds": 20}
        )

        remaining = freshness_remaining_seconds(
            policy,
            self.evidence,
            self.config,
        )

        self.assertEqual(remaining, 20)

    def test_27_custom_freshness_configuration(self):

        config = FreshnessConfig(
            max_metadata_age_seconds=120,
            max_authorization_age_seconds=30,
            max_clock_skew_seconds=0,
        )

        remaining = freshness_remaining_seconds(
            self.policy,
            self.evidence,
            config,
        )

        self.assertEqual(remaining, 20)

    def test_28_expiry_during_validation(self):

        evidence = self.evidence.model_copy(
            update={
                "authorization_verified_at":
                    self.now - 59,
            }
        )

        self.clock.side_effect = [
            self.now,
            self.now + 1,
        ]

        with self.assertRaisesRegex(
            FreshnessError,
            "FRESHNESS_WINDOW_EXPIRED",
        ):
            freshness_remaining_seconds(
                self.policy,
                evidence,
                self.config,
            )


if __name__ == "__main__":
    unittest.main()
