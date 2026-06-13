from __future__ import annotations

import pytest

from lfx.components.microsoft._shared.component_connection import (
    require_resolved_connection_id,
    resolve_microsoft_connection,
)
from lfx.components.microsoft._shared.errors import CONNECTION_NOT_FOUND, MicrosoftConnectorError


def test_resolves_only_sanitized_connection_id_fields() -> None:
    assert resolve_microsoft_connection({"connection_id": "conn-1"}, "default").connection_id == "conn-1"
    assert resolve_microsoft_connection({"resolved_connection_id": "conn-2"}, "slot-a").connection_id == "conn-2"
    assert resolve_microsoft_connection({"id": "conn-3"}, "slot-a").connection_id == "conn-3"


def test_preserves_slot_as_metadata_without_using_it_as_id() -> None:
    resolved = resolve_microsoft_connection({"connection_id": "conn-1"}, "slot-a")

    assert resolved.connection_id == "conn-1"
    assert resolved.connection_slot == "slot-a"
    assert resolve_microsoft_connection({}, "slot-a") is None


def test_rejects_default_as_connection_id() -> None:
    assert resolve_microsoft_connection({"connection_id": "default"}, "default") is None


def test_missing_connection_raises_connector_style_error() -> None:
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        require_resolved_connection_id(None, "default")

    assert exc_info.value.code == CONNECTION_NOT_FOUND
    assert exc_info.value.message == "Microsoft connection required"
    assert exc_info.value.details == {"connection_slot": "default"}
