"""Tests for the legacy main-stage schema-drift repair migration."""

from __future__ import annotations

import importlib

_REPAIR = importlib.import_module("langflow.alembic.versions.d1e2f3a4b5c6_repair_legacy_main_stage_schema_drift")


def test_repair_migration_extends_merged_main_stage_head():
    assert _REPAIR.revision == "d1e2f3a4b5c6"
    assert _REPAIR.down_revision == "c9d8e7f6a5b4"


def test_repair_migration_covers_reported_schema_drift_objects():
    repair_tables = set(_REPAIR._INDEX_REPAIR_TABLES)
    assert {
        "casbin_rule",
        "authz_role",
        "authz_role_assignment",
        "authz_team",
        "authz_team_member",
        "authz_share",
        "authz_audit_log",
        "authz_edit_lock",
        "memory_base",
        "memory_base_session",
        "memory_base_preprocessing_output",
        "memory_base_workflow_run",
        "message_ingestion_record",
        "knowledge_base",
        "ingestion_run",
        "deployment",
        "flow",
        "folder",
        "job",
        "message",
    }.issubset(repair_tables)


def test_repair_reuses_seeded_authz_foundations_migration():
    assert "langflow.alembic.versions.7c8d9e0f1a2b_authz_foundations" in _REPAIR._REPAIR_MODULES
