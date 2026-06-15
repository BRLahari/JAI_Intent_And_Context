"""Pydantic/SQLModel schemas for RBAC user groups."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from typing import Any
from uuid import UUID  # noqa: TC003

from pydantic import ConfigDict, field_validator
from sqlmodel import Field, SQLModel


class _RbacSchema(SQLModel):
    """Base schema config shared by RBAC group contracts."""

    model_config = ConfigDict(extra="forbid", from_attributes=True, populate_by_name=True)


class GroupCreateRequest(_RbacSchema):
    """Request payload for creating a group and its initial owners."""

    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    owner_user_ids: list[UUID] = Field(min_length=1)
    permission_template: list[str] | None = None

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            msg = "Group name must not be empty."
            raise ValueError(msg)
        return normalized

    @field_validator("owner_user_ids")
    @classmethod
    def deduplicate_owner_user_ids(cls, value: list[UUID]) -> list[UUID]:
        return list(dict.fromkeys(value))


class GroupUpdateRequest(_RbacSchema):
    """Request payload for updating mutable group metadata."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            msg = "Group name must not be empty."
            raise ValueError(msg)
        return normalized


class GroupListRequest(_RbacSchema):
    """Query-style filters for listing groups."""

    include_disabled: bool = False
    limit: int | None = Field(default=None, ge=1, le=500)
    offset: int = Field(default=0, ge=0)


class RoleResponse(_RbacSchema):
    """Role metadata attached to group memberships."""

    id: UUID
    name: str
    description: str | None = None
    is_system: bool = True
    is_active: bool = True
    created_at: datetime | None = None
    updated_at: datetime | None = None


class GroupPermissionResponse(_RbacSchema):
    """Permission row attached to a user group."""

    id: UUID
    group_id: UUID
    object_type: str
    action: str
    is_enabled: bool
    created_by: UUID
    created_at: datetime
    updated_by: UUID | None = None
    updated_at: datetime


class GroupMembershipSummary(_RbacSchema):
    """Membership summary embedded in group detail responses."""

    id: UUID
    group_id: UUID
    user_id: UUID
    role_id: UUID
    role: RoleResponse | str | None = None
    username: str | None = None
    email: str | None = None
    profile_image: str | None = None
    is_active: bool
    added_by: UUID
    added_at: datetime
    removed_by: UUID | None = None
    removed_at: datetime | None = None
    updated_by: UUID | None = None
    updated_at: datetime


class GroupResponse(_RbacSchema):
    """Base group response used by create, update, list, and detail endpoints."""

    id: UUID
    name: str
    description: str | None = None
    is_enabled: bool
    created_by: UUID
    created_at: datetime
    updated_by: UUID | None = None
    updated_at: datetime
    disabled_by: UUID | None = None
    disabled_at: datetime | None = None
    current_user_role: RoleResponse | str | None = None
    membership_role: RoleResponse | str | None = None
    owner_count: int | None = Field(default=0, ge=0)
    admin_count: int | None = Field(default=0, ge=0)
    member_count: int | None = Field(default=0, ge=0)
    workflow_count: int | None = Field(default=0, ge=0)


class GroupCreateResponse(GroupResponse):
    """Response returned after creating a group."""


class GroupUpdateResponse(GroupResponse):
    """Response returned after updating a group."""


class GroupListResponse(_RbacSchema):
    """Response envelope for group list results."""

    items: list[GroupResponse]
    total: int | None = Field(default=None, ge=0)
    limit: int | None = Field(default=None, ge=1)
    offset: int = Field(default=0, ge=0)


class GroupPageCapabilityResponse(_RbacSchema):
    """Current user's ability to open the RBAC group page."""

    can_access_group_page: bool
    is_superuser: bool
    managed_group_count: int
    roles: list[str]


class GroupUserSearchResult(_RbacSchema):
    """Minimal user record returned by group user search."""

    id: UUID
    username: str
    is_active: bool


class GroupUserSearchResponse(GroupUserSearchResult):
    """Response item returned by group user search."""


class GroupDetailRequest(_RbacSchema):
    """Request object for retrieving a single group detail."""

    group_id: UUID
    include_memberships: bool = True
    include_permissions: bool = True
    include_workflow_count: bool = True


class GroupDetailResponse(GroupResponse):
    """Detailed group response with membership and permission collections."""

    memberships: list[GroupMembershipSummary] = Field(default_factory=list)
    permissions: list[GroupPermissionResponse] = Field(default_factory=list)
    metadata_: dict[str, Any] | None = Field(default=None, alias="metadata")
