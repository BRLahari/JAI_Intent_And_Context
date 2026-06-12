# ruff: noqa: S101
"""Step 2 audit write tests."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from sqlmodel.ext.asyncio.session import AsyncSession

from rbac.backend.services.audit import GROUP_CREATED, create_audit_log
from rbac.backend.services.sanitizer import SENSITIVE_MASK
from rbac.backend.tests.fixtures import create_user


@pytest.mark.asyncio
async def test_audit_log_write_persists_sanitized_metadata(rbac_session: AsyncSession) -> None:
    actor = await create_user(rbac_session, "actor")

    audit_log = await create_audit_log(
        rbac_session,
        actor_user_id=actor.id,
        action=GROUP_CREATED,
        object_type="group",
        metadata={"api_key": "secret", "safe": "visible"},
    )
    await rbac_session.commit()

    assert audit_log is not None
    assert audit_log.id is not None
    assert audit_log.actor_user_id == actor.id
    assert audit_log.action == GROUP_CREATED
    assert audit_log.metadata_ == {"api_key": SENSITIVE_MASK, "safe": "visible"}
