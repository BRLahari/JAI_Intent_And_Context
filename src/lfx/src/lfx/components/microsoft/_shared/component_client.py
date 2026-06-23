"""Shared helpers for Microsoft application components that build connector clients."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping

from lfx.components.microsoft.connector_client import build_connector_client


def get_component_user_id(component: Any) -> str | None:
    """Return the runtime user id injected into a component instance, if present."""
    value = getattr(component, "_user_id", None)
    if value is None:
        value = getattr(component, "user_id", None)
    if value is None:
        return None
    candidate = str(value).strip()
    return candidate or None


def build_component_connector_client(
    component: Any,
    *,
    connection: Mapping[str, Any],
    connection_slot: str,
    connector_base_url: str | None = None,
    **client_kwargs: Any,
):
    """Build a connector client for a component, forwarding the runtime user identity."""
    return build_connector_client(
        connection=connection,
        connection_slot=connection_slot,
        connector_base_url=connector_base_url,
        user_id=get_component_user_id(component),
        **client_kwargs,
    )
