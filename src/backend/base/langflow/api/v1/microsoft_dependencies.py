"""Thin backend dependencies for binding Microsoft connector lfx services."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft.connector_service.connections import configure_repository_factory
from lfx.components.microsoft.connector_service.repositories import (
    MicrosoftConnectorRepository,
    MicrosoftConnectorRepositoryModels,
)
from sqlmodel import select

from langflow.services.auth.microsoft_token_crypto import install_microsoft_refresh_token_crypto
from langflow.services.database.models.microsoft_connector.model import (
    MicrosoftAuditLog,
    MicrosoftConfirmation,
    MicrosoftConnection,
    MicrosoftTokenRecord,
)

install_microsoft_refresh_token_crypto()

MICROSOFT_REPOSITORY_MODELS = MicrosoftConnectorRepositoryModels(
    connection=MicrosoftConnection,
    token_record=MicrosoftTokenRecord,
    confirmation=MicrosoftConfirmation,
    audit_log=MicrosoftAuditLog,
)


class MicrosoftBackendConnectorRepository(MicrosoftConnectorRepository):
    """Backend repository adapter that preserves SQLModel UUID column types."""

    async def create_connection(self, **kwargs: Any) -> Any:
        kwargs["user_id"] = coerce_uuid(kwargs["user_id"])
        return await super().create_connection(**kwargs)

    async def create_audit_log(self, **kwargs: Any) -> Any:
        kwargs["user_id"] = coerce_uuid(kwargs["user_id"])
        return await super().create_audit_log(**kwargs)


def microsoft_repository(session: Any) -> MicrosoftBackendConnectorRepository:
    """Bind the current SQLModel session to the injected Microsoft connector table models."""
    return MicrosoftBackendConnectorRepository(session, models=MICROSOFT_REPOSITORY_MODELS)


def configure_microsoft_repository(session: Any) -> None:
    """Install a session-bound lfx repository factory for connector workflows."""
    configure_repository_factory(lambda: microsoft_repository(session))


def coerce_uuid(value: Any) -> UUID:
    if isinstance(value, UUID):
        return value
    return UUID(str(value))


def actor_user_id(actor: Any) -> UUID:
    value = actor.get("user_id") if isinstance(actor, dict) else getattr(actor, "id", actor)
    return coerce_uuid(value)


async def require_connection_owner(connection_id: str, session: Any, actor: Any) -> None:
    """Raise the supplied route error when a connection is missing or owned by another user."""
    user_id = actor_user_id(actor)
    connection = (
        await session.exec(select(MicrosoftConnection).where(MicrosoftConnection.connection_id == connection_id))
    ).first()
    if connection is not None and not hasattr(connection, "user_id"):
        connection = connection[0]
    if connection is None:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.CONNECTION_NOT_FOUND,
            message="Microsoft connection was not found.",
            details={"connection_id": connection_id},
        )
    if connection.user_id != user_id:
        raise MicrosoftConnectorError(
            code=MicrosoftErrorCode.OPERATION_NOT_ALLOWED,
            message="Microsoft connection belongs to a different user.",
            details={"connection_id": connection_id},
        )



__all__ = [
    "MICROSOFT_REPOSITORY_MODELS",
    "MicrosoftBackendConnectorRepository",
    "actor_user_id",
    "coerce_uuid",
    "configure_microsoft_repository",
    "microsoft_repository",
    "require_connection_owner",
]
