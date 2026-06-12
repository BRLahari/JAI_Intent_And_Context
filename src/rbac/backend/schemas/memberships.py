"""Pydantic/SQLModel schemas for RBAC group memberships."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from uuid import UUID  # noqa: TC003

from pydantic import ConfigDict, field_validator
from sqlmodel import Field, SQLModel

from rbac.backend.constants import ROLE_ADMIN, ROLE_OWNER, ROLE_USER

SUPPORTED_ROLE_NAMES = frozenset({ROLE_OWNER, ROLE_ADMIN, ROLE_USER})


class _RbacSchema(SQLModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True, populate_by_name=True)


class MembershipCreateRequest(_RbacSchema):
    """Request payload for adding or reactivating a group member."""

    user_id: UUID
    role: str

    @field_validator("role")
    @classmethod
    def normalize_role(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in SUPPORTED_ROLE_NAMES:
            msg = f"Unsupported role: {value}"
            raise ValueError(msg)
        return normalized


class MembershipUpdateRequest(_RbacSchema):
    """Request payload for changing an active member's role."""

    role: str

    @field_validator("role")
    @classmethod
    def normalize_role(cls, value: str) -> str:
        return MembershipCreateRequest.normalize_role(value)


class MembershipListRequest(_RbacSchema):
    """Query-style filters for listing group memberships."""

    group_id: UUID
    active_only: bool = True
    role: str | None = None
    limit: int | None = Field(default=None, ge=1, le=500)
    offset: int = Field(default=0, ge=0)

    @field_validator("role")
    @classmethod
    def normalize_optional_role(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return MembershipCreateRequest.normalize_role(value)


class RoleResponse(_RbacSchema):
    """Role metadata included with membership responses when available."""

    id: UUID
    name: str
    description: str | None = None
    is_system: bool = True
    is_active: bool = True
    created_at: datetime | None = None
    updated_at: datetime | None = None


class MembershipResponse(_RbacSchema):
    """Membership response used by create, update, list, and detail operations."""

    id: UUID
    group_id: UUID
    user_id: UUID
    username: str | None = None
    email: str | None = None
    profile_image: str | None = None
    role_id: UUID
    role: RoleResponse | str | None = None
    is_active: bool
    added_by: UUID
    added_at: datetime
    removed_by: UUID | None = None
    removed_at: datetime | None = None
    updated_by: UUID | None = None
    updated_at: datetime


class MembershipCreateResponse(MembershipResponse):
    """Response returned after adding or reactivating a member."""


class MembershipUpdateResponse(MembershipResponse):
    """Response returned after changing a member role or active state."""


class MembershipListResponse(_RbacSchema):
    """Response envelope for membership list results."""

    items: list[MembershipResponse]
    total: int | None = Field(default=None, ge=0)
    limit: int | None = Field(default=None, ge=1)
    offset: int = Field(default=0, ge=0)


class MembershipDetailRequest(_RbacSchema):
    """Request object for retrieving one membership."""

    group_id: UUID
    user_id: UUID
    include_inactive: bool = False


class MembershipDetailResponse(MembershipResponse):
    """Detailed membership response."""

    group_name: str | None = None
