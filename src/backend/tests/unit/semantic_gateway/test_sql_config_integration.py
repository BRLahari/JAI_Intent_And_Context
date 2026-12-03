"""Deployment configuration and policy integration tests."""

import unittest

from unittest.mock import patch

from langflow.semantic_gateway.sql_config import (
    SQLValidationSettings,
)

from langflow.semantic_gateway.sql_policy_builder import (
    build_sql_policy,
    PolicyBuildError,
)

from langflow.semantic_gateway.sql_approval import (
    approve_sql,
    verify_approval,
)

import test_sql_identity_binding as identity_tests


class TestSQLConfigIntegration(unittest.TestCase):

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
        self.metadata = fixture.metadata
        self.grant = fixture.grant
        self.query = fixture.query

    def build(self, settings, grant=None):

        return build_sql_policy(
            self.request,
            self.metadata,
            self.grant if grant is None else grant,
            settings=settings,
        )

    def test_01_default_limits(self):

        policy = self.build(
            SQLValidationSettings()
        )

        self.assertEqual(policy.max_rows, 10000)
        self.assertEqual(policy.max_joins, 20)

    def test_02_deployment_limit_is_lower(self):

        policy = self.build(
            SQLValidationSettings(max_rows=5000)
        )

        self.assertEqual(policy.max_rows, 5000)

    def test_03_authorization_limit_is_lower(self):

        grant = self.grant.model_copy(
            update={"max_rows": 1000}
        )

        policy = self.build(
            SQLValidationSettings(max_rows=20000),
            grant,
        )

        self.assertEqual(policy.max_rows, 1000)

    def test_04_complexity_limits_applied(self):

        policy = self.build(
            SQLValidationSettings(
                max_joins=3,
                max_ctes=2,
                max_ast_nodes=1000,
                max_parameters=10,
            )
        )

        self.assertEqual(policy.max_joins, 3)
        self.assertEqual(policy.max_ctes, 2)
        self.assertEqual(policy.max_ast_nodes, 1000)
        self.assertEqual(policy.max_parameters, 10)

    def test_05_approval_ttl_applied(self):

        policy = self.build(
            SQLValidationSettings(
                approval_ttl_seconds=30
            )
        )

        self.assertEqual(
            policy.approval_ttl_seconds,
            30,
        )

    def test_06_excessive_query_limit_rejected(self):

        policy = self.build(
            SQLValidationSettings(max_rows=50)
        )

        outcome, approval = approve_sql(
            self.request,
            self.query,
            policy,
        )

        self.assertFalse(outcome.passed)
        self.assertIsNone(approval)

    def test_07_configuration_changes_policy_identity(self):

        first = self.build(
            SQLValidationSettings(max_rows=10000)
        )

        second = self.build(
            SQLValidationSettings(max_rows=5000)
        )

        self.assertNotEqual(
            first.policy_id,
            second.policy_id,
        )

    def test_08_configuration_change_invalidates_approval(self):

        first = self.build(
            SQLValidationSettings()
        )

        outcome, approval = approve_sql(
            self.request,
            self.query,
            first,
        )

        self.assertTrue(outcome.passed)

        second = self.build(
            SQLValidationSettings(max_joins=5)
        )

        self.assertFalse(
            verify_approval(
                approval,
                self.request,
                self.query,
                second,
            )
        )

    def test_09_invalid_settings_type_rejected(self):

        with self.assertRaisesRegex(
            PolicyBuildError,
            "INVALID_VALIDATION_SETTINGS",
        ):
            self.build({"max_rows": 10000})

    def test_10_invalid_model_copy_rejected(self):

        settings = SQLValidationSettings().model_copy(
            update={"max_rows": -1}
        )

        with self.assertRaisesRegex(
            PolicyBuildError,
            "INVALID_VALIDATION_SETTINGS",
        ):
            self.build(settings)

    def test_11_environment_configuration_applied(self):

        with patch.dict(
            "os.environ",
            {"JAI_SQL_VALIDATION_MAX_ROWS": "2500"},
            clear=True,
        ):

            policy = build_sql_policy(
                self.request,
                self.metadata,
                self.grant,
            )

        self.assertEqual(policy.max_rows, 2500)

    def test_12_configuration_does_not_expand_columns(self):

        policy = self.build(
            SQLValidationSettings(max_rows=20000)
        )

        self.assertEqual(
            policy.allowed_tables[0].allowed_columns,
            self.grant.tables[0].allowed_columns,
        )


# Prevent unittest from discovering the imported fixture
# class as an additional test suite.
