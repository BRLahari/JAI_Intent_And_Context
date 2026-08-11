"""Helpers for resolving sanitized Microsoft component connections."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from lfx.components.microsoft._shared.errors import CONNECTION_NOT_FOUND, MicrosoftConnectorError

_CONNECTION_ID_FIELDS = ("connection_id", "resolved_connection_id", "id")
_REQUIRED_MESSAGE = "Microsoft connection required"


@dataclass(frozen=True)
class ResolvedMicrosoftConnection:
    """Connection metadata resolved from a sanitized flow connection object."""

    connection_id: str
    connection_slot: str | None = None


def _clean_string(value: Any) -> str | None:
    if value is None:
        return None
    candidate = str(value).strip()
    return candidate or None


def resolve_microsoft_connection(
    connection: Mapping[str, Any] | None,
    connection_slot: str | None,
) -> ResolvedMicrosoftConnection | None:
    """Resolve a real connector connection id without falling back to a slot alias.

    ``connection_slot`` is preserved only as metadata. The slot may be the UI default
    alias, but it is never a connector ``connection_id`` and must not be sent to the
    connector service in place of an already-resolved id.
    """
    sanitized_connection = connection or {}
    for field_name in _CONNECTION_ID_FIELDS:
        connection_id = _clean_string(sanitized_connection.get(field_name))
        if connection_id is not None and connection_id != "default":
            return ResolvedMicrosoftConnection(
                connection_id=connection_id, connection_slot=_clean_string(connection_slot)
            )
    return None


def require_resolved_connection_id(connection: Mapping[str, Any] | None, connection_slot: str | None) -> str:
    """Return the resolved connector id or raise a controlled component error."""
    resolved = resolve_microsoft_connection(connection, connection_slot)
    if resolved is None:
        raise MicrosoftConnectorError(
            code=CONNECTION_NOT_FOUND,
            message=_REQUIRED_MESSAGE,
            details={"connection_slot": _clean_string(connection_slot)},
        )
    return resolved.connection_id
