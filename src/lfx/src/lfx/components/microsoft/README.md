# Microsoft Connector Components

Development branch: ms-connector

Service route base: `/api/v1/microsoft`

## Development rules

- Components must call Connector Service via `connection_id`.
- No refresh token in flow JSON.
- Mock mode is required for parallel component development.

## Directory ownership

- `src/lfx/src/lfx/components/microsoft/`: contract, operation registry, connector client, service domain logic, adapters, mock catalog.
- `src/backend/base/langflow/api/v1/microsoft.py`: FastAPI router thin wrapper only, delegating to lfx service code.
- `src/backend/base/langflow/services/database/models/microsoft_connector/`: SQLModel table models only, for backend database model registration.

## Persistence foundation

The connector persists only durable authorization metadata and operation records; OAuth exchanges are
intentionally out of scope for this layer. Domain contracts and repository orchestration stay in
`src/lfx/src/lfx/components/microsoft/connector_service/`, while backend SQLModel table classes live
in `src/backend/base/langflow/services/database/models/microsoft_connector/` so the database model
registry can import them into `SQLModel.metadata`.

Persistent records:

- `MicrosoftConnection`: per-user Microsoft connection status, tenant/user identifiers, granted scopes,
  consent flags, lifecycle timestamps, and non-secret metadata.
- `MicrosoftTokenRecord`: encrypted refresh-token material plus access-token expiry metadata and scope
  snapshots. Do not persist raw long-lived access tokens or unencrypted refresh tokens.
- `MicrosoftConfirmation`: confirmation records for protected operations, including payload hashes,
  previews, expiry, and the `pending -> approved -> consumed` lifecycle.
- `MicrosoftAuditLog`: append-only operation audit events keyed by connection, tenant/user context,
  operation metadata, status, request hash, response status, and sanitized error context.

`MicrosoftConnectorRepository` requires callers to inject the database session and table classes instead
of importing `langflow.*` from lfx. Keep that dependency boundary intact when wiring the repository from
backend routes or services.


## Internal connector route security

Connector service route wrappers must authenticate internal calls before invoking service-domain logic. Use
`verify_internal_api_key(request, settings)` from `connector_service/security.py` and pass the active
`MicrosoftConnectorSettings` instance. The helper reads the expected key from
`settings.connector_internal_api_key` (environment variable
`LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY`) and accepts the submitted key only from this stable
internal header:

- `X-Langflow-Microsoft-Connector-Key`

Submitted API keys, client secrets, and refresh tokens are secrets. Do not write them to logs, audit context,
error messages, flow JSON, mock fixtures, or connector metadata. Use `extract_connector_headers(request)` only
for sanitized non-secret metadata such as tenant, user, correlation, and request identifiers. Use
`require_connector_enabled(settings)` before executing connector operations so disabled deployments fail with a
controlled response.

## Shared contract layer

The `_shared/` package contains stable contracts used by Microsoft canvas components, connector
client code, connector service code, tests, and future backend route wrappers. These models and enum
values are user-facing because they can appear in flow JSON, audit records, API responses, and mock
fixtures.

Stable enums:

- `RiskLevel`: `read`, `write_low`, `write_high`, `destructive`
- `ApiFamily`: `microsoft_graph`, `powerbi_rest`, `fabric_rest`, `dataverse_web_api`
- `ServiceName`: `graph`, `powerbi`, `fabric`, `dataverse`
- `ConnectionStatus`: `pending`, `active`, `expired`, `revoked`, `failed`
- `ConfirmationStatus`: `pending`, `approved`, `expired`, `consumed`, `rejected`

Stable error codes live in `_shared/errors.py`. Do not replace controlled Microsoft connector errors
with raw exceptions at API or component boundaries. Unknown operations must raise a controlled
Microsoft error such as `OPERATION_NOT_IMPLEMENTED`, not `KeyError`.

## Operation registry

The connector service registry lives under `connector_service/registry/`:

- `operation_spec.py` defines `OperationSpec`, the stable metadata shape for invokable operations.
- `operations.py` registers Phase 1, Phase 2, and Phase 3 Microsoft operations.
- `__init__.py` exports registry helpers for callers.

Registry helpers:

- `get_operation_spec(operation: str) -> OperationSpec`
- `list_operation_specs() -> list[OperationSpec]`
- `validate_required_scopes(request_scopes, granted_scopes)`
- `operation_requires_confirmation(operation: str) -> bool`

## Rules for adding operations

Downstream teams adding a Microsoft operation must append a new `OperationSpec` in
`connector_service/registry/operations.py` and must not repurpose an existing operation name.
Operation names are backwards-compatible contracts for saved flows, mocks, audit records, and service
adapters.

Each new operation must define:

- `operation`: unique stable string identifier. Do not rename after release.
- `application`: user-readable Microsoft product area.
- `service`: one of the stable `ServiceName` values.
- `api_family`: one of the stable `ApiFamily` values.
- `risk_level`: one of the stable `RiskLevel` values.
- `required_scopes`: the exact Microsoft OAuth scopes required before invocation.
- `description`: concise behavior summary for UI, audit, and documentation surfaces.
- `supports_mock`: whether mock execution is available for component development.
- `requires_confirmation`: whether user confirmation is required before execution.
- `request_fields` and `response_fields`: stable field names used by adapters, mocks, and docs.

Risk policy is enforced by `OperationSpec`: every `write_high` and `destructive` operation must set
`requires_confirmation=True`. If an operation can send messages, alter business records, delete data,
or create externally visible effects, classify it conservatively and require confirmation.

## Backward compatibility expectations

- Do not change enum values, error code strings, operation names, or published request/response field
  names once released.
- To replace behavior, add a new operation name and mark the old downstream implementation as legacy
  where applicable.
- Expanding optional metadata is acceptable when old requests and saved flows continue to validate.
- Tightening required scopes is a breaking change for existing connections; prefer introducing a new
  operation if the permission contract changes materially.
- Keep mock support aligned with registry metadata so component teams can build in parallel without
  live Microsoft tenants.
