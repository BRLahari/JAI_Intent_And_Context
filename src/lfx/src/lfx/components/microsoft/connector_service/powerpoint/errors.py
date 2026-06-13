"""PowerPoint processing errors mapped to Microsoft connector contracts."""

from __future__ import annotations

from typing import Any

from lfx.components.microsoft._shared.errors import INVALID_INPUT, OPERATION_NOT_ALLOWED, MicrosoftConnectorError


def invalid_input(message: str, **details: Any) -> MicrosoftConnectorError:
    return MicrosoftConnectorError(code=INVALID_INPUT, message=message, details=details)


def converter_unavailable(message: str, **details: Any) -> MicrosoftConnectorError:
    return MicrosoftConnectorError(code=OPERATION_NOT_ALLOWED, message=message, details=details)


__all__ = ["converter_unavailable", "invalid_input"]
