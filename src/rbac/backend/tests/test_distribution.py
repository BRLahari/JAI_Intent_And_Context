# ruff: noqa: S101
"""Step 2 workflow distribution tests."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from langflow.services.database.models.flow.model import Flow
from sqlmodel import select

if TYPE_CHECKING:
    from sqlmodel.ext.asyncio.session import AsyncSession

from rbac.backend.constants import (
    DISTRIBUTION_STATUS_FAILED,
    DISTRIBUTION_STATUS_SKIPPED,
    DISTRIBUTION_STATUS_SUCCESS,
    ROLE_OWNER,
    ROLE_USER,
)
from rbac.backend.crud import distributions as distribution_crud
from rbac.backend.models import FlowDistributionTarget
from rbac.backend.services.distribution import distribute_workflow
from rbac.backend.services.workflow_assignments import assign_workflow_to_group
from rbac.backend.tests.fixtures import add_membership, create_flow, create_group, create_user


@pytest.mark.asyncio
async def test_distribution_records_partial_failure_and_received_workflow_markers(
    rbac_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await create_user(rbac_session, "owner")
    success_target = await create_user(rbac_session, "success")
    failed_target = await create_user(rbac_session, "failed")
    outsider = await create_user(rbac_session, "outsider")
    group = await create_group(rbac_session, owner)
    await add_membership(rbac_session, group, owner, ROLE_OWNER)
    await add_membership(rbac_session, group, success_target, ROLE_USER)
    await add_membership(rbac_session, group, failed_target, ROLE_USER)
    source_flow = await create_flow(
        rbac_session,
        owner,
        name="Shared Flow",
        data={"nodes": [{"data": {"api_key": "secret", "safe": "visible"}}], "edges": []},
    )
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
        target_user_ids=[success_target.id, failed_target.id, outsider.id],
    )
    await rbac_session.commit()

    statuses_by_user = {target.target_user_id: target.status for target in result.targets}
    assert statuses_by_user == {
        success_target.id: DISTRIBUTION_STATUS_SUCCESS,
        failed_target.id: DISTRIBUTION_STATUS_FAILED,
        outsider.id: DISTRIBUTION_STATUS_SKIPPED,
    }
    success_marker = next(target for target in result.targets if target.target_user_id == success_target.id)
    failed_marker = next(target for target in result.targets if target.target_user_id == failed_target.id)
    assert success_marker.target_flow_id is not None
    assert failed_marker.target_flow_id is None
    assert failed_marker.error == "copy failed"

    copied_flow = (await rbac_session.exec(select(Flow).where(Flow.id == success_marker.target_flow_id))).one()
    assert copied_flow.user_id == success_target.id
    assert copied_flow.folder_id is not None
    assert copied_flow.data["nodes"][0]["data"] == {"api_key": None, "safe": "visible"}

    persisted_markers = (await rbac_session.exec(select(FlowDistributionTarget))).all()
    assert {marker.id for marker in persisted_markers} == {marker.id for marker in result.targets}
