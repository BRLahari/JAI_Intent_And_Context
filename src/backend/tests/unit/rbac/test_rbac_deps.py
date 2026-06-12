"""Tests for RBAC-only authentication dependencies."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Annotated

import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient
from langflow.services.auth.service import AuthService
from langflow.services.auth.utils import ACCESS_TOKEN_TYPE, create_token
from langflow.services.database.models.user.model import User
from lfx.services.deps import injectable_session_scope
from lfx.services.manager import get_service_manager
from lfx.services.schema import ServiceType

from rbac.backend.api.deps import get_current_active_rbac_user

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from sqlmodel.ext.asyncio.session import AsyncSession


@pytest.fixture
async def rbac_auth_user(async_session: AsyncSession) -> User:
    user = User(username="rbac-session-user", password="hashed", is_active=True)  # noqa: S106
    async_session.add(user)
    await async_session.commit()
    await async_session.refresh(user)
    return user


@pytest.fixture
async def rbac_auth_token(rbac_auth_user: User) -> AsyncGenerator[str, None]:
    service_manager = get_service_manager()
    original_factories = service_manager.factories.copy()
    original_services = service_manager.services.copy()
    original_service_classes = service_manager.service_classes.copy()
    original_factory_registered = service_manager.factory_registered
    original_plugins_discovered = service_manager._plugins_discovered

    service_manager.factories.clear()
    service_manager.services.clear()
    service_manager.service_classes.clear()
    service_manager.factory_registered = False
    service_manager._plugins_discovered = True
    service_manager.register_service_class(ServiceType.AUTH_SERVICE, AuthService)

    yield create_token(
        {"sub": str(rbac_auth_user.id), "type": ACCESS_TOKEN_TYPE},
        expires_delta=timedelta(minutes=5),
    )

    service_manager.factories = original_factories
    service_manager.services = original_services
    service_manager.service_classes = original_service_classes
    service_manager.factory_registered = original_factory_registered
    service_manager._plugins_discovered = original_plugins_discovered


@pytest.fixture
async def rbac_auth_client(async_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    app = FastAPI()

    async def get_test_session() -> AsyncGenerator[AsyncSession, None]:
        yield async_session

    @app.get("/rbac/me")
    async def read_rbac_user(
        current_user: Annotated[User, Depends(get_current_active_rbac_user)],
    ) -> dict[str, str]:
        return {"username": current_user.username}

    app.dependency_overrides[injectable_session_scope] = get_test_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        yield client
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_rbac_dependency_rejects_x_api_key_header(
    rbac_auth_client: AsyncClient,
    rbac_auth_token: str,
) -> None:
    response = await rbac_auth_client.get(
        "/rbac/me",
        headers={"Authorization": f"Bearer {rbac_auth_token}", "x-api-key": "api-key-value"},
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_rbac_dependency_rejects_x_api_key_query(
    rbac_auth_client: AsyncClient,
    rbac_auth_token: str,
) -> None:
    response = await rbac_auth_client.get(
        "/rbac/me",
        headers={"Authorization": f"Bearer {rbac_auth_token}"},
        params={"x-api-key": "api-key-value"},
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_rbac_dependency_allows_active_session_user(
    rbac_auth_client: AsyncClient,
    rbac_auth_token: str,
    rbac_auth_user: User,
) -> None:
    response = await rbac_auth_client.get("/rbac/me", headers={"Authorization": f"Bearer {rbac_auth_token}"})

    assert response.status_code == 200
    assert response.json() == {"username": rbac_auth_user.username}
