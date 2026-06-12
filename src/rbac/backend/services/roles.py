"""Role catalog seed helpers for RBAC V1."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlmodel import col, select

from rbac.backend.constants import ROLE_ADMIN, ROLE_OWNER, ROLE_USER
from rbac.backend.models import Role

if TYPE_CHECKING:
    from sqlmodel.ext.asyncio.session import AsyncSession


_SYSTEM_ROLE_SEEDS = (
    {
        "id": UUID("11111111-1111-4111-8111-111111111111"),
        "name": ROLE_OWNER,
        "description": "RBAC V1 group owner role",
        "is_system": True,
        "is_active": True,
    },
    {
        "id": UUID("22222222-2222-4222-8222-222222222222"),
        "name": ROLE_ADMIN,
        "description": "RBAC V1 group admin role",
        "is_system": True,
        "is_active": True,
    },
    {
        "id": UUID("33333333-3333-4333-8333-333333333333"),
        "name": ROLE_USER,
        "description": "RBAC V1 group user role",
        "is_system": True,
        "is_active": True,
    },
)


async def ensure_system_roles(session: AsyncSession) -> list[Role]:
    """Ensure the built-in RBAC roles exist exactly once by role name."""
    role_names = [role_seed["name"] for role_seed in _SYSTEM_ROLE_SEEDS]
    statement = select(Role).where(col(Role.name).in_(role_names))
    existing_roles = {role.name: role for role in (await session.exec(statement)).all()}

    ensured_roles: list[Role] = []
    for role_seed in _SYSTEM_ROLE_SEEDS:
        role = existing_roles.get(role_seed["name"])
        if role is None:
            role = Role(**role_seed)
        else:
            role.description = role_seed["description"]
            role.is_system = role_seed["is_system"]
            role.is_active = role_seed["is_active"]
        session.add(role)
        ensured_roles.append(role)

    await session.flush()
    return ensured_roles
