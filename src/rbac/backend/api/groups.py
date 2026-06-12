"""FastAPI routes for RBAC group management."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated
from uuid import UUID  # noqa: TC003

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from lfx.services.deps import injectable_session_scope

from rbac.backend.api.deps import get_current_active_rbac_user
from rbac.backend.schemas.groups import (
    GroupCreateRequest,
    GroupCreateResponse,
    GroupDetailResponse,
    GroupListRequest,
    GroupResponse,
    GroupUpdateRequest,
    GroupUpdateResponse,
)
from rbac.backend.services import groups as group_service

if TYPE_CHECKING:
    from langflow.services.database.models.user.model import User, UserRead
    from sqlmodel.ext.asyncio.session import AsyncSession

router = APIRouter(prefix="/groups", tags=["Groups"])

CurrentRbacUser = Annotated["User | UserRead", Depends(get_current_active_rbac_user)]
DbSession = Annotated["AsyncSession", Depends(injectable_session_scope)]


@router.get("", response_model=list[GroupResponse])
async def list_groups(
    current_user: CurrentRbacUser,
    session: DbSession,
    include_disabled: Annotated[bool, Query()] = GroupListRequest.model_fields["include_disabled"].default,
) -> list[GroupResponse]:
    """List groups visible to the current RBAC session user."""
    try:
        groups = await group_service.list_groups(session, current_user, include_disabled=include_disabled)
    except PermissionError as exc:
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    return [GroupResponse.model_validate(group) for group in groups]


@router.post("", response_model=GroupCreateResponse, status_code=status.HTTP_201_CREATED)
async def create_group(
    payload: GroupCreateRequest,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> GroupCreateResponse:
    """Create a new RBAC group with initial owner memberships."""
    try:
        detail = await group_service.create_group(
            session,
            current_user,
            name=payload.name,
            description=payload.description,
            owner_user_ids=payload.owner_user_ids,
            permission_template=payload.permission_template,
        )
        await session.commit()
    except PermissionError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    except LookupError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    except ValueError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_400_BAD_REQUEST, exc) from exc
    return GroupCreateResponse.model_validate(detail.group)


@router.get("/{group_id}", response_model=GroupDetailResponse)
async def get_group(
    group_id: UUID,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> GroupDetailResponse:
    """Return RBAC group details for an authorized session user."""
    try:
        detail = await group_service.get_group_detail(session, current_user, group_id)
    except PermissionError as exc:
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    except LookupError as exc:
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    response = GroupDetailResponse.model_validate(detail.group)
    response.memberships = [membership.model_dump() for membership in detail.memberships]
    response.permissions = [permission.model_dump() for permission in detail.permissions]
    return response


@router.patch("/{group_id}", response_model=GroupUpdateResponse)
async def update_group(
    group_id: UUID,
    payload: GroupUpdateRequest,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> GroupUpdateResponse:
    """Update mutable RBAC group metadata."""
    try:
        group = await group_service.update_group(
            session,
            current_user,
            group_id,
            name=payload.name,
            description=payload.description,
        )
        await session.commit()
    except PermissionError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    except LookupError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    except ValueError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_400_BAD_REQUEST, exc) from exc
    return GroupUpdateResponse.model_validate(group)


@router.delete("/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_group(
    group_id: UUID,
    current_user: CurrentRbacUser,
    session: DbSession,
) -> Response:
    """Disable an RBAC group."""
    try:
        await group_service.disable_group(session, current_user, group_id)
        await session.commit()
    except PermissionError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_403_FORBIDDEN, exc) from exc
    except LookupError as exc:
        await session.rollback()
        raise _http_error(status.HTTP_404_NOT_FOUND, exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _http_error(status_code: int, exc: Exception) -> HTTPException:
    return HTTPException(status_code=status_code, detail=str(exc))
