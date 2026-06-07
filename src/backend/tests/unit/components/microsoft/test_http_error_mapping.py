from fastapi import status
from langflow.api.v1.microsoft import _status_code_from_microsoft_error
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode


def _error(code: MicrosoftErrorCode) -> MicrosoftConnectorError:
    return MicrosoftConnectorError(code=code, message="Controlled Microsoft connector error.")


def test_microsoft_error_codes_map_to_route_http_statuses() -> None:
    expected_statuses = {
        MicrosoftErrorCode.CONNECTION_NOT_FOUND: status.HTTP_404_NOT_FOUND,
        MicrosoftErrorCode.CONNECTION_INACTIVE: status.HTTP_409_CONFLICT,
        MicrosoftErrorCode.OPERATION_NOT_ALLOWED: status.HTTP_403_FORBIDDEN,
        MicrosoftErrorCode.MISSING_PERMISSION: status.HTTP_403_FORBIDDEN,
        MicrosoftErrorCode.TENANT_NOT_ALLOWED: status.HTTP_403_FORBIDDEN,
        MicrosoftErrorCode.TOKEN_REFRESH_FAILED: status.HTTP_400_BAD_REQUEST,
        MicrosoftErrorCode.RATE_LIMITED: status.HTTP_429_TOO_MANY_REQUESTS,
        MicrosoftErrorCode.INVALID_INPUT: status.HTTP_400_BAD_REQUEST,
        MicrosoftErrorCode.OPERATION_NOT_IMPLEMENTED: status.HTTP_501_NOT_IMPLEMENTED,
    }

    for error_code, expected_status in expected_statuses.items():
        assert _status_code_from_microsoft_error(_error(error_code)) == expected_status
