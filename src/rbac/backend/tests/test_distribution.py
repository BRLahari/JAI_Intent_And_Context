# ruff: noqa: S101
"""Step 2 workflow distribution tests."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from langflow.services.database.models.flow.model import AccessTypeEnum, Flow
from langflow.services.database.models.folder.model import Folder
from pydantic import ValidationError
from sqlmodel import select

if TYPE_CHECKING:
    from sqlmodel.ext.asyncio.session import AsyncSession

from rbac.backend.constants import (
    ACTION_DISTRIBUTE,
    DISTRIBUTION_STATUS_FAILED,
    DISTRIBUTION_STATUS_SKIPPED,
    DISTRIBUTION_STATUS_SUCCESS,
    OBJECT_WORKFLOW,
    RECEIVED_WORKFLOWS_FOLDER_NAME,
    ROLE_OWNER,
    ROLE_USER,
)
from rbac.backend.crud import distributions as distribution_crud
from rbac.backend.crud import workflow_assignments as assignment_crud
from rbac.backend.models import FlowDistributionTarget, RbacAuditLog, UserGroupPermission, WorkflowGroupAssignment
from rbac.backend.schemas.distribution import DistributionCreateRequest
from rbac.backend.services import distribution as distribution_service
from rbac.backend.services.audit import WORKFLOW_ASSIGNED_TO_GROUP
from rbac.backend.services.distribution import distribute_workflow
from rbac.backend.services.workflow_assignments import assign_workflow_to_group
from rbac.backend.tests.fixtures import add_membership, create_flow, create_group, create_user


async def set_distribute_permission_enabled(rbac_session: AsyncSession, group_id, *, is_enabled: bool) -> None:
    permission = (
        await rbac_session.exec(
            select(UserGroupPermission).where(
                UserGroupPermission.group_id == group_id,
                UserGroupPermission.object_type == OBJECT_WORKFLOW,
                UserGroupPermission.action == ACTION_DISTRIBUTE,
            )
        )
    ).one()
    permission.is_enabled = is_enabled
    rbac_session.add(permission)
    await rbac_session.commit()


def test_distribution_create_request_target_selection_validator_contract() -> None:
    with pytest.raises(ValidationError, match="target_user_ids must contain at least one user"):
        DistributionCreateRequest.model_validate({"all_active_members": False})

    with pytest.raises(ValidationError, match="target_user_ids must contain at least one user"):
        DistributionCreateRequest.model_validate({"all_active_members": False, "target_user_ids": []})

    all_active_payload = DistributionCreateRequest.model_validate({"all_active_members": True, "target_user_ids": []})
    assert all_active_payload.all_active_members is True
    assert all_active_payload.target_user_ids == []

    with pytest.raises(ValidationError, match="target_user_ids cannot be specified"):
        DistributionCreateRequest.model_validate(
            {
                "all_active_members": True,
                "target_user_ids": ["00000000-0000-0000-0000-000000000001"],
            }
        )

    explicit_target_id = "00000000-0000-0000-0000-000000000002"
    payload = DistributionCreateRequest.model_validate({"target_user_ids": [explicit_target_id]})

    assert payload.all_active_members is False
    assert payload.auto_assign_source_to_group is True
    assert [str(target_user_id) for target_user_id in payload.target_user_ids or []] == [explicit_target_id]


@pytest.mark.asyncio
async def test_distribution_records_partial_failure_and_received_workflow_markers(
    rbac_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await create_user(rbac_session, "owner")
    success_target = await create_user(rbac_session, "success")
    failed_target = await create_user(rbac_session, "failed")
    inactive_target = await create_user(rbac_session, "inactive", active=False)
    outsider = await create_user(rbac_session, "outsider")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, success_target, ROLE_USER)
    await add_membership(rbac_session, group, failed_target, ROLE_USER)
    await add_membership(rbac_session, group, inactive_target, ROLE_USER)
    existing_folder = Folder(name=RECEIVED_WORKFLOWS_FOLDER_NAME, user_id=success_target.id)
    rbac_session.add(existing_folder)
    await rbac_session.commit()
    await rbac_session.refresh(existing_folder)
    source_flow = await create_flow(
        rbac_session,
        owner,
        name="Shared Flow",
        data={"nodes": [{"data": {"api_key": "secret", "safe": "visible"}}], "edges": []},
    )
    source_flow.endpoint_name = "shared-flow-endpoint"
    source_flow.access_type = AccessTypeEnum.PUBLIC
    await rbac_session.commit()
    await assign_workflow_to_group(rbac_session, owner, group_id=group.id, flow_id=source_flow.id)
    original_create_flow_copy = distribution_crud.create_flow_copy

    async def fail_for_one_target(session: AsyncSession, flow: Flow) -> Flow:
        if flow.user_id == failed_target.id:
            msg = "copy failed"
            raise RuntimeError(msg)
        return await original_create_flow_copy(session, flow)

    monkeypatch.setattr(distribution_crud, "create_flow_copy", fail_for_one_target)

    result = await distribute_workflow(
        rbac_session,
        owner,
        group_id=group.id,
        flow_id=source_flow.id,
        target_user_ids=[success_target.id, failed_target.id, inactive_target.id, outsider.id],
    )
    await rbac_session.commit()

    statuses_by_user = {target.target_user_id: target.status for target in result.targets}
    assert statuses_by_user == {
        success_target.id: DISTRIBUTION_STATUS_SUCCESS,
        failed_target.id: DISTRIBUTION_STATUS_FAILED,
        inactive_target.id: DISTRIBUTION_STATUS_SKIPPED,
        outsider.id: DISTRIBUTION_STATUS_SKIPPED,
    }
    success_marker = next(target for target in result.targets if target.target_user_id == success_target.id)
    failed_marker = next(target for target in result.targets if target.target_user_id == failed_target.id)
    inactive_marker = next(target for target in result.targets if target.target_user_id == inactive_target.id)
    outsider_marker = next(target for target in result.targets if target.target_user_id == outsider.id)
    assert success_marker.target_flow_id is not None
    assert failed_marker.target_flow_id is None
    assert failed_marker.error == "copy failed"
    assert inactive_marker.target_flow_id is None
    assert inactive_marker.error == "Target user is not an active group member."
    assert outsider_marker.target_flow_id is None
    assert outsider_marker.error == "Target user is not an active group member."

    copied_flow = (await rbac_session.exec(select(Flow).where(Flow.id == success_marker.target_flow_id))).one()
    assert copied_flow.user_id == success_target.id
    assert copied_flow.folder_id == existing_folder.id
    assert copied_flow.access_type == AccessTypeEnum.PRIVATE
    assert copied_flow.endpoint_name is None
    assert copied_flow.data["nodes"][0]["data"] == {"api_key": None, "safe": "visible"}
    assert copied_flow.data["nodes"][0]["data"]["api_key"] != "******"

    target_flow_assignment = (
        await rbac_session.exec(
            select(WorkflowGroupAssignment).where(
                WorkflowGroupAssignment.flow_id == success_marker.target_flow_id,
                WorkflowGroupAssignment.group_id == group.id,
                WorkflowGroupAssignment.is_active.is_(True),
            )
        )
    ).first()
    assert target_flow_assignment is None

    persisted_markers = (await rbac_session.exec(select(FlowDistributionTarget))).all()
    assert {marker.id for marker in persisted_markers} == {marker.id for marker in result.targets}


@pytest.mark.asyncio
async def test_distribution_service_requires_explicit_target_selection(
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "explicit-selection-owner")
    target = await create_user(rbac_session, "explicit-selection-target")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, target, ROLE_USER)
    source_flow = await create_flow(rbac_session, owner, name="Explicit Selection Flow")
    await assign_workflow_to_group(rbac_session, owner, group_id=group.id, flow_id=source_flow.id)

    with pytest.raises(ValueError, match="target_user_ids must contain at least one user"):
        await distribute_workflow(rbac_session, owner, group_id=group.id, flow_id=source_flow.id)

    assert (await rbac_session.exec(select(FlowDistributionTarget))).all() == []


@pytest.mark.asyncio
async def test_distribution_service_all_active_members_accepts_empty_target_user_ids(
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "empty-all-active-owner")
    target = await create_user(rbac_session, "empty-all-active-target")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, target, ROLE_USER)
    source_flow = await create_flow(rbac_session, owner, name="Empty All Active Flow")
    await assign_workflow_to_group(rbac_session, owner, group_id=group.id, flow_id=source_flow.id)

    result = await distribute_workflow(
        rbac_session,
        owner,
        group_id=group.id,
        flow_id=source_flow.id,
        target_user_ids=[],
        all_active_members=True,
    )

    assert [target_result.target_user_id for target_result in result.targets] == [target.id]
    assert result.targets[0].status == DISTRIBUTION_STATUS_SUCCESS


async def test_distribution_service_rejects_conflicting_target_selection(
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "conflicting-selection-owner")
    target = await create_user(rbac_session, "conflicting-selection-target")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, target, ROLE_USER)
    source_flow = await create_flow(rbac_session, owner, name="Conflicting Selection Flow")
    await assign_workflow_to_group(rbac_session, owner, group_id=group.id, flow_id=source_flow.id)

    with pytest.raises(ValueError, match="target_user_ids cannot be specified"):
        await distribute_workflow(
            rbac_session,
            owner,
            group_id=group.id,
            flow_id=source_flow.id,
            target_user_ids=[target.id],
            all_active_members=True,
        )

    assert (await rbac_session.exec(select(FlowDistributionTarget))).all() == []


@pytest.mark.asyncio
async def test_distribution_service_all_active_members_distributes_to_active_members(
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "service-all-active-owner")
    target = await create_user(rbac_session, "service-all-active-target")
    inactive_target = await create_user(rbac_session, "service-all-active-inactive", active=False)
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, target, ROLE_USER)
    await add_membership(rbac_session, group, inactive_target, ROLE_USER)
    source_flow = await create_flow(rbac_session, owner, name="Service All Active Flow")
    await assign_workflow_to_group(rbac_session, owner, group_id=group.id, flow_id=source_flow.id)

    result = await distribute_workflow(
        rbac_session,
        owner,
        group_id=group.id,
        flow_id=source_flow.id,
        all_active_members=True,
    )

    assert [target_result.target_user_id for target_result in result.targets] == [target.id]
    assert result.targets[0].status == DISTRIBUTION_STATUS_SUCCESS


@pytest.mark.asyncio
async def test_distribution_service_explicit_target_user_ids_distributes_only_to_those_users(
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "service-explicit-owner")
    target = await create_user(rbac_session, "service-explicit-target")
    other_target = await create_user(rbac_session, "service-explicit-other")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, target, ROLE_USER)
    await add_membership(rbac_session, group, other_target, ROLE_USER)
    source_flow = await create_flow(rbac_session, owner, name="Service Explicit Flow")
    await assign_workflow_to_group(rbac_session, owner, group_id=group.id, flow_id=source_flow.id)

    result = await distribute_workflow(
        rbac_session,
        owner,
        group_id=group.id,
        flow_id=source_flow.id,
        target_user_ids=[target.id],
    )

    assert [target_result.target_user_id for target_result in result.targets] == [target.id]
    assert result.targets[0].status == DISTRIBUTION_STATUS_SUCCESS


@pytest.mark.asyncio
async def test_distribution_auto_assign_source_writes_assignment_audit_for_created_assignment(
    rbac_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await create_user(rbac_session, "auto-assign-created-owner")
    target = await create_user(rbac_session, "auto-assign-created-target")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, target, ROLE_USER)
    source_flow = await create_flow(rbac_session, owner, name="Auto Assign Created Flow")
    original_assign_workflow_to_group = distribution_service.assign_workflow_to_group
    assignment_service_calls = 0

    async def track_assignment_service_call(*args, **kwargs):
        nonlocal assignment_service_calls
        assignment_service_calls += 1
        return await original_assign_workflow_to_group(*args, **kwargs)

    monkeypatch.setattr(distribution_service, "assign_workflow_to_group", track_assignment_service_call)

    result = await distribute_workflow(
        rbac_session,
        owner,
        group_id=group.id,
        flow_id=source_flow.id,
        target_user_ids=[target.id],
        auto_assign_source_to_group=True,
    )
    await rbac_session.commit()

    assert result.assignment is not None
    assert assignment_service_calls == 1
    audit_log = (
        await rbac_session.exec(
            select(RbacAuditLog).where(
                RbacAuditLog.action == WORKFLOW_ASSIGNED_TO_GROUP,
                RbacAuditLog.object_id == result.assignment.id,
            )
        )
    ).one()
    assert audit_log.object_type == "workflow_group_assignment"
    assert audit_log.group_id == group.id
    assert audit_log.metadata_ == {
        "flow_id": str(source_flow.id),
        "assignment_id": str(result.assignment.id),
        "source": "distribution_auto_assign",
    }


@pytest.mark.asyncio
async def test_distribution_auto_assign_source_writes_assignment_audit_for_reactivated_assignment(
    rbac_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await create_user(rbac_session, "auto-assign-reactivated-owner")
    target = await create_user(rbac_session, "auto-assign-reactivated-target")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, target, ROLE_USER)
    source_flow = await create_flow(rbac_session, owner, name="Auto Assign Reactivated Flow")
    inactive_assignment = await assignment_crud.create_assignment(
        rbac_session,
        group_id=group.id,
        flow_id=source_flow.id,
        assigned_by=owner.id,
    )
    inactive_assignment = await assignment_crud.deactivate_assignment(
        rbac_session,
        inactive_assignment,
        removed_by=owner.id,
    )
    await rbac_session.commit()
    original_assign_workflow_to_group = distribution_service.assign_workflow_to_group
    assignment_service_calls = 0

    async def track_assignment_service_call(*args, **kwargs):
        nonlocal assignment_service_calls
        assignment_service_calls += 1
        return await original_assign_workflow_to_group(*args, **kwargs)

    monkeypatch.setattr(distribution_service, "assign_workflow_to_group", track_assignment_service_call)

    result = await distribute_workflow(
        rbac_session,
        owner,
        group_id=group.id,
        flow_id=source_flow.id,
        target_user_ids=[target.id],
        auto_assign_source_to_group=True,
    )
    await rbac_session.commit()

    assert result.assignment is not None
    assert assignment_service_calls == 1
    assert result.assignment.id == inactive_assignment.id
    assert result.assignment.is_active is True
    audit_log = (
        await rbac_session.exec(
            select(RbacAuditLog).where(
                RbacAuditLog.action == WORKFLOW_ASSIGNED_TO_GROUP,
                RbacAuditLog.object_id == result.assignment.id,
            )
        )
    ).one()
    assert audit_log.object_type == "workflow_group_assignment"
    assert audit_log.group_id == group.id
    assert audit_log.metadata_ == {
        "flow_id": str(source_flow.id),
        "assignment_id": str(result.assignment.id),
        "source": "distribution_auto_assign",
    }


@pytest.mark.asyncio
async def test_distribution_auto_assign_source_skips_assignment_audit_for_existing_active_assignment(
    rbac_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await create_user(rbac_session, "auto-assign-existing-owner")
    target = await create_user(rbac_session, "auto-assign-existing-target")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, target, ROLE_USER)
    source_flow = await create_flow(rbac_session, owner, name="Auto Assign Existing Flow")
    assignment = await assign_workflow_to_group(rbac_session, owner, group_id=group.id, flow_id=source_flow.id)
    await rbac_session.commit()
    original_assign_workflow_to_group = distribution_service.assign_workflow_to_group
    assignment_service_calls = 0

    async def track_assignment_service_call(*args, **kwargs):
        nonlocal assignment_service_calls
        assignment_service_calls += 1
        return await original_assign_workflow_to_group(*args, **kwargs)

    monkeypatch.setattr(distribution_service, "assign_workflow_to_group", track_assignment_service_call)

    result = await distribute_workflow(
        rbac_session,
        owner,
        group_id=group.id,
        flow_id=source_flow.id,
        target_user_ids=[target.id],
        auto_assign_source_to_group=True,
    )
    await rbac_session.commit()

    assert result.assignment == assignment
    assert assignment_service_calls == 1
    audit_logs = (
        await rbac_session.exec(
            select(RbacAuditLog).where(
                RbacAuditLog.action == WORKFLOW_ASSIGNED_TO_GROUP,
                RbacAuditLog.object_id == assignment.id,
            )
        )
    ).all()
    assert len(audit_logs) == 1


@pytest.mark.asyncio
async def test_distribution_sanitizes_copy_when_request_attempts_to_disable_sanitization(
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "sanitize-owner")
    target = await create_user(rbac_session, "sanitize-target")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, target, ROLE_USER)
    source_flow = await create_flow(
        rbac_session,
        owner,
        name="Sensitive Flow",
        data={
            "nodes": [
                {
                    "data": {
                        "api_key": "secret-key",
                        "token": "secret-token",
                        "safe": "visible",
                    }
                }
            ],
            "edges": [],
        },
    )
    await assign_workflow_to_group(rbac_session, owner, group_id=group.id, flow_id=source_flow.id)

    payload = DistributionCreateRequest.model_validate(
        {
            "target_user_ids": [target.id],
            "mode": "COPY",
            "sanitize_secrets": False,
        }
    )
    result = await distribute_workflow(
        rbac_session,
        owner,
        group_id=group.id,
        flow_id=source_flow.id,
        target_user_ids=payload.target_user_ids,
        mode=payload.mode,
        sanitize_secrets=payload.sanitize_secrets,
    )
    await rbac_session.commit()

    assert payload.sanitize_secrets is True
    assert result.distribution.sanitize_secrets is True
    target_marker = result.targets[0]
    assert target_marker.status == DISTRIBUTION_STATUS_SUCCESS
    assert target_marker.target_flow_id is not None
    copied_flow = (await rbac_session.exec(select(Flow).where(Flow.id == target_marker.target_flow_id))).one()
    assert copied_flow.data["nodes"][0]["data"] == {
        "api_key": None,
        "token": None,
        "safe": "visible",
    }


@pytest.mark.asyncio
async def test_distribution_copy_clears_nested_template_secret_field_values(
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "nested-template-secret-owner")
    target = await create_user(rbac_session, "nested-template-secret-target")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, target, ROLE_USER)
    source_data = {
        "nodes": [
            {
                "id": "nested-node",
                "data": {
                    "node": {
                        "template": {
                            "password_flag_record": {
                                "password": True,
                                "value": "flag-secret",
                                "display_name": "Password Flag",
                            },
                            "password_type_record": {
                                "type": "password",
                                "value": "type-secret",
                                "display_name": "Password Type",
                            },
                            "field_name_api_key_record": {
                                "field_name": "SERVICE_API_KEY",
                                "value": "field-name-secret",
                                "display_name": "Service API Key",
                            },
                            "key_api_key_record": {
                                "key": "VENDOR_API_KEY",
                                "value": "key-secret",
                                "display_name": "Vendor API Key",
                            },
                            "name_api_key_record": {
                                "name": "MODEL_API_KEY",
                                "value": "name-secret",
                                "display_name": "Model API Key",
                            },
                            "plain_record": {
                                "name": "plain_input",
                                "value": "visible",
                                "display_name": "Plain Input",
                            },
                        }
                    }
                },
            }
        ],
        "edges": [],
    }
    source_flow = await create_flow(rbac_session, owner, name="Nested Template Secret Flow", data=source_data)
    await assign_workflow_to_group(rbac_session, owner, group_id=group.id, flow_id=source_flow.id)

    result = await distribute_workflow(
        rbac_session,
        owner,
        group_id=group.id,
        flow_id=source_flow.id,
        target_user_ids=[target.id],
    )
    await rbac_session.commit()

    target_marker = result.targets[0]
    assert target_marker.status == DISTRIBUTION_STATUS_SUCCESS
    assert target_marker.target_flow_id is not None
    copied_flow = (await rbac_session.exec(select(Flow).where(Flow.id == target_marker.target_flow_id))).one()
    copied_template = copied_flow.data["nodes"][0]["data"]["node"]["template"]

    assert copied_template["password_flag_record"]["value"] is None
    assert copied_template["password_type_record"]["value"] is None
    assert copied_template["field_name_api_key_record"]["value"] is None
    assert copied_template["key_api_key_record"]["value"] is None
    assert copied_template["name_api_key_record"]["value"] is None
    assert copied_template["plain_record"]["value"] == "visible"
    assert "flag-secret" not in json.dumps(copied_flow.data)
    assert "type-secret" not in json.dumps(copied_flow.data)
    assert "field-name-secret" not in json.dumps(copied_flow.data)
    assert "key-secret" not in json.dumps(copied_flow.data)
    assert "name-secret" not in json.dumps(copied_flow.data)


@pytest.mark.asyncio
async def test_distribution_copy_clears_template_secret_values_and_preserves_metadata(
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "template-secret-owner")
    target = await create_user(rbac_session, "template-secret-target")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, target, ROLE_USER)
    source_data = {
        "nodes": [
            {
                "id": "openai-node",
                "data": {
                    "node": {
                        "template": {
                            "openai_api_key": {
                                "name": "OPENAI_API_KEY",
                                "display_name": "OpenAI API Key",
                                "value": "sk-live",
                                "password": True,
                                "load_from_db": True,
                                "variables": ["OPENAI_API_KEY"],
                                "variable_reference": "OPENAI_API_KEY",
                            },
                            "suffix_secret": {
                                "name": "provider_token",
                                "value": "token-live",
                                "password": False,
                                "load_from_db": True,
                            },
                            "plain_control": {
                                "name": "plain_control",
                                "value": "visible",
                                "password": False,
                                "load_from_db": False,
                            },
                        }
                    }
                },
            }
        ],
        "edges": [],
    }
    source_flow = await create_flow(rbac_session, owner, name="Template Secret Flow", data=source_data)
    await assign_workflow_to_group(rbac_session, owner, group_id=group.id, flow_id=source_flow.id)

    result = await distribute_workflow(
        rbac_session,
        owner,
        group_id=group.id,
        flow_id=source_flow.id,
        target_user_ids=[target.id],
    )
    await rbac_session.commit()

    target_marker = result.targets[0]
    assert target_marker.status == DISTRIBUTION_STATUS_SUCCESS
    assert target_marker.target_flow_id is not None
    copied_flow = (await rbac_session.exec(select(Flow).where(Flow.id == target_marker.target_flow_id))).one()
    copied_template = copied_flow.data["nodes"][0]["data"]["node"]["template"]

    assert copied_template["openai_api_key"] == {
        "name": "OPENAI_API_KEY",
        "display_name": "OpenAI API Key",
        "value": None,
        "password": True,
        "load_from_db": True,
    }
    assert copied_template["suffix_secret"] == {
        "name": "provider_token",
        "value": None,
        "password": False,
        "load_from_db": True,
    }
    assert copied_template["plain_control"] == {
        "name": "plain_control",
        "value": "visible",
        "password": False,
        "load_from_db": False,
    }
    assert "sk-live" not in json.dumps(copied_flow.data)
    assert "token-live" not in json.dumps(copied_flow.data)


@pytest.mark.asyncio
async def test_get_or_create_received_workflows_folder_recreates_missing_folder(
    rbac_session: AsyncSession,
) -> None:
    recipient = await create_user(rbac_session, "recipient")
    deleted_folder = Folder(name=RECEIVED_WORKFLOWS_FOLDER_NAME, user_id=recipient.id)
    rbac_session.add(deleted_folder)
    await rbac_session.commit()
    deleted_folder_id = deleted_folder.id

    await rbac_session.delete(deleted_folder)
    await rbac_session.commit()

    recreated_folder = await distribution_crud.get_or_create_received_workflows_folder(
        rbac_session,
        user_id=recipient.id,
    )
    await rbac_session.commit()

    assert recreated_folder.name == RECEIVED_WORKFLOWS_FOLDER_NAME
    assert recreated_folder.user_id == recipient.id
    assert recreated_folder.id != deleted_folder_id


@pytest.mark.asyncio
async def test_distribute_workflow_requires_enabled_distribute_permission(
    rbac_session: AsyncSession,
) -> None:
    owner = await create_user(rbac_session, "distribution-permission-owner")
    target = await create_user(rbac_session, "distribution-permission-target")
    group = await create_group(rbac_session, owner, name="distribution-permission-group")
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, target, ROLE_USER)
    source_flow = await create_flow(rbac_session, owner, name="Distribution Permission Flow")
    await assign_workflow_to_group(rbac_session, owner, group_id=group.id, flow_id=source_flow.id)

    await set_distribute_permission_enabled(rbac_session, group.id, is_enabled=False)
    with pytest.raises(PermissionError):
        await distribute_workflow(
            rbac_session,
            owner,
            group_id=group.id,
            flow_id=source_flow.id,
            target_user_ids=[target.id],
        )

    await set_distribute_permission_enabled(rbac_session, group.id, is_enabled=True)
    result = await distribute_workflow(
        rbac_session,
        owner,
        group_id=group.id,
        flow_id=source_flow.id,
        target_user_ids=[target.id],
    )

    assert len(result.targets) == 1
    assert result.targets[0].status == DISTRIBUTION_STATUS_SUCCESS
    assert result.targets[0].target_flow_id is not None
