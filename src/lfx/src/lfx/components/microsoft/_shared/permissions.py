"""Permission helpers shared by Microsoft connector components and services."""

from collections.abc import Iterable

from lfx.components.microsoft._shared.errors import MISSING_PERMISSION, MicrosoftConnectorError


def validate_required_scopes(request_scopes: Iterable[str], granted_scopes: Iterable[str]) -> None:
    """Validate that every requested Microsoft scope is present in the granted scope set.

    Scope comparison is case-insensitive for defensive handling of persisted token metadata while
    preserving the original missing scope values in the raised error details.
    """
    requested = tuple(request_scopes)
    granted_normalized = {scope.lower() for scope in granted_scopes}
    missing = [scope for scope in requested if scope.lower() not in granted_normalized]
    if missing:
        raise MicrosoftConnectorError(
            code=MISSING_PERMISSION,
            message="The Microsoft connection is missing required permissions.",
            details={"missing_scopes": missing},
        )
