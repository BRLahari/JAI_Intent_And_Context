from __future__ import annotations

import inspect
from typing import Any

from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft.connector_service.adapters import (
    BaseMicrosoftAdapter,
    MicrosoftAdapterError,
    MicrosoftRateLimitError,
    PermissionAdapterError,
    RateLimitError,
)


def test_base_adapter_execute_contract_uses_access_token_signature() -> None:
    signature = inspect.signature(BaseMicrosoftAdapter.execute)

    assert list(signature.parameters) == ["self", "operation_spec", "invoke_request", "access_token"]
    assert signature.return_annotation == "dict[str, Any]"


async def test_base_adapter_can_be_implemented_with_required_signature() -> None:
    class EchoAdapter(BaseMicrosoftAdapter):
        async def execute(self, operation_spec: Any, invoke_request: Any, access_token: str) -> dict[str, Any]:
            return {
                "operation": operation_spec.operation,
                "request_operation": invoke_request.operation,
                "access_token": access_token,
            }

    adapter = EchoAdapter()
    result = await adapter.execute(
        operation_spec=type("OperationSpec", (), {"operation": "outlook.search_emails"})(),
        invoke_request=type("InvokeRequest", (), {"operation": "outlook.search_emails"})(),
        access_token="test-token",  # noqa: S106
    )

    assert result == {
        "operation": "outlook.search_emails",
        "request_operation": "outlook.search_emails",
        "access_token": "test-token",
    }


def test_adapter_errors_align_to_microsoft_error_codes() -> None:
    api_error = MicrosoftAdapterError("Graph request failed")
    rate_limit = RateLimitError()
    permission_error = PermissionAdapterError(details={"scope": "Mail.Read"})
    not_implemented = MicrosoftAdapterError.operation_not_implemented("graph.todo.future")

    assert isinstance(api_error, MicrosoftConnectorError)
    assert api_error.code == MicrosoftErrorCode.MICROSOFT_API_ERROR.value
    assert rate_limit.code == MicrosoftErrorCode.RATE_LIMITED.value
    assert permission_error.code == MicrosoftErrorCode.MISSING_PERMISSION.value
    assert permission_error.details == {"scope": "Mail.Read"}
    assert not_implemented.code == MicrosoftErrorCode.OPERATION_NOT_IMPLEMENTED.value
    assert not_implemented.details == {"operation": "graph.todo.future"}


def test_microsoft_rate_limit_error_remains_backward_compatible() -> None:
    error = MicrosoftRateLimitError("custom throttling message")

    assert isinstance(error, RateLimitError)
    assert error.code == MicrosoftErrorCode.RATE_LIMITED.value
    assert error.message == "custom throttling message"
