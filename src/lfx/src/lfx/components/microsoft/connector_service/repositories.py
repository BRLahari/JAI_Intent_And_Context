"""Persistence repositories for Microsoft connector state.

The lfx package owns the Microsoft connector domain workflow, but it must not
import backend table classes from ``langflow.*``.  This module keeps that
boundary explicit: callers inject the SQLAlchemy/SQLModel session and the model
classes that represent the four persistence tables.
"""

from __future__ import annotations

import inspect
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Generic, TypeVar
from uuid import uuid4

from sqlalchemy import select

from lfx.components.microsoft._shared.confirmation import ConfirmationStatus
from lfx.components.microsoft._shared.schemas import ConnectionStatus

if TYPE_CHECKING:
    from collections.abc import Sequence

ModelT = TypeVar("ModelT")
ConnectionModelT = TypeVar("ConnectionModelT")
TokenRecordModelT = TypeVar("TokenRecordModelT")
ConfirmationModelT = TypeVar("ConfirmationModelT")
AuditLogModelT = TypeVar("AuditLogModelT")


@dataclass(frozen=True, slots=True)
class MicrosoftConnectorRepositoryModels(
    Generic[ConnectionModelT, TokenRecordModelT, ConfirmationModelT, AuditLogModelT]
):
    """Injected table classes used by :class:`MicrosoftConnectorRepository`.

    Backend code should bind this with its SQLModel table classes.  Tests and
    other runtimes may inject SQLAlchemy declarative models with matching column
    names instead.
    """

    connection: type[ConnectionModelT]
    token_record: type[TokenRecordModelT]
    confirmation: type[ConfirmationModelT]
    audit_log: type[AuditLogModelT]


class ConfirmationTransitionError(ValueError):
    """Raised when a confirmation status transition violates the domain contract."""


class MicrosoftConnectorRepository(Generic[ConnectionModelT, TokenRecordModelT, ConfirmationModelT, AuditLogModelT]):
    """Repository for Microsoft connector persistence state.

    The repository is async-friendly but also works with regular SQLModel
    ``Session`` instances: every public method is ``async`` and awaits async
    session operations only when the injected session returns awaitables.
    """

    def __init__(
        self,
        session: Any,
        *,
        models: MicrosoftConnectorRepositoryModels[
            ConnectionModelT,
            TokenRecordModelT,
            ConfirmationModelT,
            AuditLogModelT,
        ]
        | None = None,
        connection_model: type[ConnectionModelT] | None = None,
        token_record_model: type[TokenRecordModelT] | None = None,
        confirmation_model: type[ConfirmationModelT] | None = None,
        audit_log_model: type[AuditLogModelT] | None = None,
        auto_commit: bool = True,
    ) -> None:
        self.session = session
        self.auto_commit = auto_commit
        self.models = models or self._build_models(
            connection_model=connection_model,
            token_record_model=token_record_model,
            confirmation_model=confirmation_model,
            audit_log_model=audit_log_model,
        )

    @staticmethod
    def _build_models(
        *,
        connection_model: type[ConnectionModelT] | None,
        token_record_model: type[TokenRecordModelT] | None,
        confirmation_model: type[ConfirmationModelT] | None,
        audit_log_model: type[AuditLogModelT] | None,
    ) -> MicrosoftConnectorRepositoryModels[ConnectionModelT, TokenRecordModelT, ConfirmationModelT, AuditLogModelT]:
        if not all((connection_model, token_record_model, confirmation_model, audit_log_model)):
            msg = (
                "MicrosoftConnectorRepository requires injected model classes; "
                "lfx does not import langflow backend SQLModel tables directly."
            )
            raise ValueError(msg)
        return MicrosoftConnectorRepositoryModels(
            connection=connection_model,
            token_record=token_record_model,
            confirmation=confirmation_model,
            audit_log=audit_log_model,
        )

    async def create_connection(
        self,
        *,
        connection_id: str | None = None,
        user_id: Any,
        tenant_id: str,
        microsoft_user_id: str,
        user_principal_name: str,
        status: ConnectionStatus = ConnectionStatus.PENDING,
        provider: str = "microsoft",
        granted_scopes: Sequence[str] | None = None,
        admin_consent_granted: bool = False,
        expires_at: datetime | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ConnectionModelT:
        """Create and persist a Microsoft connection record."""
        record = self._new_model(
            self.models.connection,
            connection_id=connection_id or self._new_id("mconn"),
            user_id=user_id,
            tenant_id=tenant_id,
            microsoft_user_id=microsoft_user_id,
            user_principal_name=user_principal_name,
            provider=provider,
            status=self._enum_value(status),
            granted_scopes=list(granted_scopes or []),
            admin_consent_granted=admin_consent_granted,
            expires_at=expires_at,
            metadata=metadata or {},
        )
        await self._add_commit_refresh(record)
        return record

    async def get_connection(self, connection_id: str) -> ConnectionModelT | None:
        """Return a connection by its stable ``connection_id``."""
        return await self._one_by(self.models.connection, "connection_id", connection_id)

    async def update_connection_status(
        self,
        connection_id: str,
        status: ConnectionStatus,
        *,
        revoked_at: datetime | None = None,
        expires_at: datetime | None = None,
        granted_scopes: Sequence[str] | None = None,
    ) -> ConnectionModelT | None:
        """Update a connection status using shared domain status values."""
        connection = await self.get_connection(connection_id)
        if connection is None:
            return None
        connection.status = self._enum_value(status)
        if expires_at is not None and self._has_model_attr(connection, "expires_at"):
            connection.expires_at = expires_at
        if revoked_at is not None and self._has_model_attr(connection, "revoked_at"):
            connection.revoked_at = revoked_at
        if granted_scopes is not None and self._has_model_attr(connection, "granted_scopes"):
            connection.granted_scopes = list(granted_scopes)
        self._touch_updated_at(connection)
        await self._commit_refresh(connection)
        return connection

    async def update_connection_identity(
        self,
        connection_id: str,
        *,
        microsoft_user_id: str | None = None,
        user_principal_name: str | None = None,
    ) -> ConnectionModelT | None:
        """Update Microsoft identity fields after OAuth profile discovery."""
        connection = await self.get_connection(connection_id)
        if connection is None:
            return None
        if microsoft_user_id and self._has_model_attr(connection, "microsoft_user_id"):
            connection.microsoft_user_id = microsoft_user_id
        if user_principal_name and self._has_model_attr(connection, "user_principal_name"):
            connection.user_principal_name = user_principal_name
        self._touch_updated_at(connection)
        await self._commit_refresh(connection)
        return connection

    async def save_refresh_token(
        self,
        connection_id: str,
        *,
        encrypted_refresh_token: str,
        access_token_expires_at: datetime | None = None,
        token_type: str = "Bearer",  # noqa: S107
        scope_snapshot: Sequence[str] | None = None,
    ) -> TokenRecordModelT:
        """Create or update the encrypted refresh-token record for a connection.

        Only an already-encrypted token value is accepted.  Raw refresh tokens
        must be encrypted by the caller before crossing this repository boundary.
        """
        token_record = await self.get_token_record(connection_id)
        values = {
            "connection_id": connection_id,
            "encrypted_refresh_token": encrypted_refresh_token,
            "access_token_expires_at": access_token_expires_at,
            "token_type": token_type,
            "scope_snapshot": list(scope_snapshot or []),
        }
        if token_record is None:
            token_record = self._new_model(self.models.token_record, **values)
            await self._add_commit_refresh(token_record)
        else:
            for key, value in values.items():
                if self._has_model_attr(token_record, key):
                    setattr(token_record, key, value)
            self._touch_updated_at(token_record)
            await self._commit_refresh(token_record)
        return token_record

    async def get_token_record(self, connection_id: str) -> TokenRecordModelT | None:
        """Return the encrypted token metadata for a connection."""
        return await self._one_by(self.models.token_record, "connection_id", connection_id)

    async def create_confirmation(
        self,
        *,
        confirmation_id: str | None = None,
        connection_id: str,
        operation: str,
        risk_level: str,
        payload_hash: str,
        expires_at: datetime,
        preview: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
        status: ConfirmationStatus = ConfirmationStatus.PENDING,
    ) -> ConfirmationModelT:
        """Create a pending confirmation for a protected operation."""
        confirmation = self._new_model(
            self.models.confirmation,
            confirmation_id=confirmation_id or self._new_id("mconf"),
            connection_id=connection_id,
            operation=operation,
            risk_level=risk_level,
            payload_hash=payload_hash,
            preview=preview or {},
            status=self._enum_value(status),
            expires_at=expires_at,
            context=context or {},
        )
        await self._add_commit_refresh(confirmation)
        return confirmation

    async def get_confirmation(self, confirmation_id: str) -> ConfirmationModelT | None:
        """Return a confirmation by its stable ``confirmation_id``."""
        return await self._get_confirmation(confirmation_id)

    async def save_confirmation(self, confirmation: ConfirmationModelT) -> ConfirmationModelT:
        """Persist in-memory confirmation domain changes."""
        self._touch_updated_at(confirmation)
        await self._commit_refresh(confirmation)
        return confirmation

    async def approve_confirmation(self, confirmation_id: str) -> ConfirmationModelT | None:
        """Transition a confirmation from ``pending`` to ``approved``."""
        confirmation = await self._get_confirmation(confirmation_id)
        if confirmation is None:
            return None
        self._require_confirmation_status(
            confirmation,
            allowed=ConfirmationStatus.PENDING,
            action="approve",
        )
        confirmation.status = ConfirmationStatus.APPROVED.value
        now = self._utc_now()
        if self._has_model_attr(confirmation, "approved_at"):
            confirmation.approved_at = now
        self._touch_updated_at(confirmation, now=now)
        await self._commit_refresh(confirmation)
        return confirmation

    async def consume_confirmation(self, confirmation_id: str) -> ConfirmationModelT | None:
        """Transition a confirmation from ``approved`` to ``consumed``."""
        confirmation = await self._get_confirmation(confirmation_id)
        if confirmation is None:
            return None
        self._require_confirmation_status(
            confirmation,
            allowed=ConfirmationStatus.APPROVED,
            action="consume",
        )
        now = self._utc_now()
        confirmation.status = ConfirmationStatus.CONSUMED.value
        if self._has_model_attr(confirmation, "consumed_at"):
            confirmation.consumed_at = now
        self._touch_updated_at(confirmation, now=now)
        await self._commit_refresh(confirmation)
        return confirmation

    async def create_audit_log(
        self,
        *,
        audit_id: str | None = None,
        connection_id: str,
        user_id: Any,
        tenant_id: str,
        application: str,
        operation: str,
        service: str,
        api_family: str,
        risk_level: str,
        status: str | None = None,
        success: bool | None = None,
        request_hash: str,
        response_status: int | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        confirmation_id: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> AuditLogModelT:
        """Append an audit log entry for a connector operation."""
        audit_context = dict(context or {})
        if confirmation_id is not None:
            audit_context.setdefault("confirmation_id", confirmation_id)
        record = self._new_model(
            self.models.audit_log,
            audit_id=audit_id or self._new_id("maudit"),
            connection_id=connection_id,
            user_id=user_id,
            tenant_id=tenant_id,
            application=application,
            operation=operation,
            service=service,
            api_family=api_family,
            risk_level=risk_level,
            status=status or ("success" if success else "failed"),
            request_hash=request_hash,
            response_status=response_status,
            error_code=error_code,
            error_message=error_message,
            context=audit_context,
        )
        await self._add_commit_refresh(record)
        return record

    async def get_audit_log(self, audit_id: str) -> AuditLogModelT | None:
        """Return an audit log by its stable ``audit_id``."""
        return await self._one_by(self.models.audit_log, "audit_id", audit_id)

    async def mark_audit_success(
        self,
        audit_id: str,
        *,
        response_status: int | None = None,
        context: dict[str, Any] | None = None,
    ) -> AuditLogModelT | None:
        """Mark an audit record successful by its stable ``audit_id``."""
        return await self._mark_audit(
            audit_id,
            status="success",
            response_status=response_status,
            error_code=None,
            error_message=None,
            context=context,
        )

    async def mark_audit_failure(
        self,
        audit_id: str,
        *,
        response_status: int | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> AuditLogModelT | None:
        """Mark an audit record failed by its stable ``audit_id``."""
        return await self._mark_audit(
            audit_id,
            status="failed",
            response_status=response_status,
            error_code=error_code,
            error_message=error_message,
            context=context,
        )

    async def _mark_audit(
        self,
        audit_id: str,
        *,
        status: str,
        response_status: int | None,
        error_code: str | None,
        error_message: str | None,
        context: dict[str, Any] | None,
    ) -> AuditLogModelT | None:
        audit = await self._one_by(self.models.audit_log, "audit_id", audit_id)
        if audit is None:
            return None
        for key, value in (
            ("status", status),
            ("response_status", response_status),
            ("error_code", error_code),
            ("error_message", error_message),
        ):
            if self._has_model_attr(audit, key):
                setattr(audit, key, value)
        if context is not None and self._has_model_attr(audit, "context"):
            audit.context = {**dict(getattr(audit, "context", {}) or {}), **context}
        self._touch_updated_at(audit)
        await self._commit_refresh(audit)
        return audit

    async def list_audit_logs(
        self,
        *,
        connection_id: str | None = None,
        user_id: Any | None = None,
        tenant_id: str | None = None,
        operation: str | None = None,
        application: str | None = None,
        status: str | None = None,
        limit: int | None = None,
    ) -> list[AuditLogModelT]:
        """List audit logs with optional filters in newest-first stable order."""
        model = self.models.audit_log
        statement = select(model)
        for attr_name, value in (
            ("connection_id", connection_id),
            ("user_id", user_id),
            ("tenant_id", tenant_id),
            ("operation", operation),
            ("application", application),
            ("status", status),
        ):
            if value is not None:
                statement = statement.where(getattr(model, attr_name) == value)
        order_columns = []
        if hasattr(model, "created_at"):
            order_columns.append(model.created_at.desc())
        if hasattr(model, "id"):
            order_columns.append(model.id.desc())
        elif hasattr(model, "audit_id"):
            order_columns.append(model.audit_id.desc())
        if order_columns:
            statement = statement.order_by(*order_columns)
        if limit is not None:
            statement = statement.limit(limit)
        return await self._all(statement)

    async def _get_confirmation(self, confirmation_id: str) -> ConfirmationModelT | None:
        return await self._one_by(self.models.confirmation, "confirmation_id", confirmation_id)

    def _require_confirmation_status(
        self,
        confirmation: ConfirmationModelT,
        *,
        allowed: ConfirmationStatus,
        action: str,
    ) -> None:
        status = confirmation.status
        current = status.value if isinstance(status, ConfirmationStatus) else str(status)
        if current == ConfirmationStatus.CONSUMED.value:
            msg = f"Cannot {action} consumed confirmation {getattr(confirmation, 'confirmation_id', '<unknown>')}."
            raise ConfirmationTransitionError(msg)
        if current != allowed.value:
            msg = (
                f"Cannot {action} confirmation {getattr(confirmation, 'confirmation_id', '<unknown>')} "
                f"from status {current!r}; expected {allowed.value!r}."
            )
            raise ConfirmationTransitionError(msg)

    async def _one_by(self, model: type[ModelT], attr_name: str, value: Any) -> ModelT | None:
        statement = select(model).where(getattr(model, attr_name) == value)
        return await self._first(statement)

    async def _first(self, statement: Any) -> Any | None:
        result = await self._execute(statement)
        if hasattr(result, "scalars"):
            return result.scalars().first()
        return result.first()

    async def _all(self, statement: Any) -> list[Any]:
        result = await self._execute(statement)
        if hasattr(result, "scalars"):
            return list(result.scalars().all())
        return list(result.all())

    async def _execute(self, statement: Any) -> Any:
        executor = getattr(self.session, "exec", None) or self.session.execute
        result = executor(statement)
        if inspect.isawaitable(result):
            return await result
        return result

    async def _add_commit_refresh(self, record: Any) -> None:
        add_result = self.session.add(record)
        if inspect.isawaitable(add_result):
            await add_result
        await self._commit_refresh(record)

    async def _commit_refresh(self, record: Any) -> None:
        if self.auto_commit:
            commit_result = self.session.commit()
            if inspect.isawaitable(commit_result):
                await commit_result
        refresh = getattr(self.session, "refresh", None)
        if refresh is not None:
            refresh_result = refresh(record)
            if inspect.isawaitable(refresh_result):
                await refresh_result

    @classmethod
    def _new_model(cls, model: type[ModelT], **values: Any) -> ModelT:
        record = model()
        for key, value in values.items():
            attr_name = cls._resolve_model_attr(record, key)
            if attr_name is not None:
                setattr(record, attr_name, value)
        return record

    @staticmethod
    def _resolve_model_attr(record: Any, key: str) -> str | None:
        if key == "metadata" and hasattr(record, "metadata_"):
            return "metadata_"
        if hasattr(record, key):
            return key
        return None

    @staticmethod
    def _has_model_attr(record: Any, key: str) -> bool:
        return hasattr(record, key)

    @classmethod
    def _touch_updated_at(cls, record: Any, *, now: datetime | None = None) -> None:
        if cls._has_model_attr(record, "updated_at"):
            record.updated_at = now or cls._utc_now()

    @staticmethod
    def _enum_value(value: Any) -> Any:
        return value.value if hasattr(value, "value") else value

    @staticmethod
    def _new_id(prefix: str) -> str:
        return f"{prefix}_{uuid4().hex}"

    @staticmethod
    def _utc_now() -> datetime:
        return datetime.now(timezone.utc)


__all__ = [
    "ConfirmationTransitionError",
    "MicrosoftConnectorRepository",
    "MicrosoftConnectorRepositoryModels",
]
