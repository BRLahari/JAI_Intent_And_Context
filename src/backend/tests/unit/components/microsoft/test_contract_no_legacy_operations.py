"""Contract tests ensuring Microsoft connector exposes only application-level operations."""

import re

from lfx.components.microsoft.connector_service.registry import list_operation_specs


def _legacy_operation(*parts: str) -> str:
    return ".".join(parts)


LEGACY_OPERATION_NAMES = {
    _legacy_operation("graph", "mail", "messages", "list"),
    _legacy_operation("graph", "mail", "send"),
    _legacy_operation("dataverse", "rows", "update"),
}
LEGACY_PREFIXES = ("graph.", "dataverse.rows.")
SECRET_FIELD_NAMES = {
    "access_token",
    "refresh_token",
    "encrypted_refresh_token",
    "client_secret",
    "connector_api_key",
}


def test_registry_does_not_expose_legacy_service_level_operations() -> None:
    operation_names = {spec.operation for spec in list_operation_specs()}

    assert operation_names.isdisjoint(LEGACY_OPERATION_NAMES)
    assert all(not operation.startswith(LEGACY_PREFIXES) for operation in operation_names)


def test_registry_operations_are_application_level_contract_names() -> None:
    for spec in list_operation_specs():
        namespace, _, action = spec.operation.partition(".")
        assert namespace == spec.application or spec.application.startswith(f"{namespace}_")
        assert action
        assert re.fullmatch(r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*", spec.operation)


def test_registry_metadata_never_advertises_secret_fields() -> None:
    for spec in list_operation_specs():
        public_fields = set(spec.request_fields) | set(spec.response_fields)
        assert public_fields.isdisjoint(SECRET_FIELD_NAMES)
