# Microsoft Connector Components

This directory contains the Microsoft connector contracts that Langflow canvas components use to connect to Microsoft services through backend-owned OAuth, policy, confirmation, adapter, and audit flows.

## Architecture overview

The Microsoft connector is split so application components remain canvas-facing and token-blind while the connector service owns security-sensitive Microsoft integration work:

- **Application components** live at the canvas layer. They collect user-visible inputs such as `connection_id`, operation-specific params/body fields, and non-secret context. They must not implement Microsoft OAuth, token refresh, direct Graph/Power BI/Fabric/Dataverse calls, confirmation persistence, or audit persistence.
- **`connector_client`** is the component-facing async client layer in `src/lfx/src/lfx/components/microsoft/connector_client/`. `client.py` wraps backend connector routes, validates envelopes, normalizes confirmation responses, and redacts connector errors. `mock_client.py` provides deterministic local behavior without backend or Microsoft network calls.
- **Connector service** code in `src/lfx/src/lfx/components/microsoft/connector_service/` owns shared connector logic that can be imported by the backend: OAuth URL/callback processing, tenant policy, state validation, invoke policy, operation resolution, token crypto integration points, repositories, and adapter selection.
- **Backend routes under `/api/v1/microsoft`** are implemented by the Langflow backend router and expose health, operation metadata, connection creation/status/revocation, OAuth callback completion, invoke, confirmations, and audit queries. Public user routes use normal Langflow auth. Internal routes use connector-owned headers and `LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY`.
- **Operation registry** in `src/lfx/src/lfx/components/microsoft/connector_service/registry/operations.py` is the stable contract for every operation name, application, service, API family, risk level, rollout phase, required scopes, mock support flag, confirmation requirement, request fields, and response fields.
- **Adapters** in `src/lfx/src/lfx/components/microsoft/connector_service/adapters/` execute registered operations. Mock adapters return deterministic responses. Live adapters map registered operation names to fixed Microsoft API paths and never accept arbitrary URLs from invoke payloads.
- **Confirmations** protect high-risk operations. The invoke pipeline creates or validates one-time confirmation records tied to the exact operation, connection, payload hash, approval state, and expiry before adapter execution.
- **Audit storage** records sanitized operation lifecycle events. Audit entries capture operation metadata, connection/user context, status, timestamps, and sanitized data/error details without access tokens, refresh tokens, encrypted token material, client secrets, or connector API keys.

## Development branch

Development branch: ms-connector

## Application folder ownership

Shared contract, service, and client code may remain in `_shared`, `connector_service`, and `connector_client`.
Application component code must live in the corresponding application directory under
`src/lfx/src/lfx/components/microsoft/`. Each application's Component classes, tool schemas, operation wrappers, mock
fixtures, README, and unit test helpers must be kept in that directory or in the corresponding test mirror. Do not
scatter application-specific code in the Microsoft component root directory.

Application components may only call the Microsoft Graph Connector Service through `MicrosoftConnectorClient`. They
must not directly handle OAuth, refresh tokens, client secrets, or direct Microsoft API calls.

| Application directory | `application` value |
| --- | --- |
| `graph_connection` | `graph_connection` |
| `outlook_mail` | `outlook_mail` |
| `calendar` | `calendar` |
| `sharepoint` | `sharepoint` |
| `teams` | `teams` |
| `excel` | `excel` |
| `todo` | `todo` |
| `onedrive` | `onedrive` |
| `planner` | `planner` |
| `onenote` | `onenote` |
| `bookings` | `bookings` |
| `powerbi` | `powerbi` |
| `fabric` | `fabric` |
| `dataverse` | `dataverse` |
| `dynamics` | `dynamics` |
| `e2e_testing` | `e2e_testing` |

## Route base

Route base: /api/v1/microsoft

The backend router is mounted under the API v1 prefix, so connector routes are addressed as `/api/v1/microsoft/...`.

## Environment variables

`MicrosoftConnectorSettings` uses the `LANGFLOW_MICROSOFT_` prefix. Configure these settings through environment variables:

| Environment variable | Default | Applies to | Description |
| --- | --- | --- | --- |
| `LANGFLOW_MICROSOFT_CONNECTOR_ENABLED` | `false` | mock/live | Enables the backend Microsoft connector routes and service flow. |
| `LANGFLOW_MICROSOFT_CONNECTOR_MODE` | `mock` | mock/live | Connector execution mode. Supported values are `mock` and `live`. |
| `LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY` | unset | mock/live | Backend-internal shared secret required by internal invoke/client routes. Keep it out of flows, component inputs, logs, audit context, and examples. |
| `LANGFLOW_MICROSOFT_OAUTH_STATE_SECRET` | unset | live | Secret used to sign/validate OAuth state. Required for secure live OAuth state handling. |
| `LANGFLOW_MICROSOFT_CLIENT_ID` | unset | live | Microsoft Entra application client ID. Required in live mode. |
| `LANGFLOW_MICROSOFT_CLIENT_SECRET` | unset | live | Microsoft Entra application client secret. Required in live mode and must remain backend-only. |
| `LANGFLOW_MICROSOFT_TENANT_MODE` | `common` | live | Tenant selector for OAuth. Supported values are `common`, `organizations`, and `tenant`. |
| `LANGFLOW_MICROSOFT_TENANT_ID` | unset | live | Required when `LANGFLOW_MICROSOFT_TENANT_MODE=tenant`; identifies the single Entra tenant used for OAuth/token exchange. |
| `LANGFLOW_MICROSOFT_REDIRECT_URI` | unset | live | Redirect URI registered on the Entra app. It must point to the backend OAuth callback, for example `http://localhost:7860/api/v1/microsoft/oauth/callback`. |
| `LANGFLOW_MICROSOFT_ALLOWED_TENANTS` | empty | live | Optional comma-separated allowlist of tenant IDs accepted by tenant policy. |
| `LANGFLOW_MICROSOFT_BLOCKED_TENANTS` | empty | live | Optional comma-separated blocklist of tenant IDs rejected by tenant policy. |
| `LANGFLOW_MICROSOFT_CONFIRMATION_TTL_SECONDS` | `600` | mock/live | Positive integer TTL for pending high-risk operation confirmations, read through `MicrosoftConnectorSettings.confirmation_ttl_seconds`. |
| `LANGFLOW_MICROSOFT_DESTRUCTIVE_OPERATIONS_ENABLED` | `false` | mock/live | Policy gate for destructive operations after confirmation. Keep disabled unless the deployment explicitly allows destructive Microsoft actions. |
| `LANGFLOW_MICROSOFT_OAUTH_STATE_TTL_SECONDS` | `600` | live | Positive integer TTL for OAuth state records. |
| `LANGFLOW_MICROSOFT_HTTP_TIMEOUT_SECONDS` | `30.0` | live | Positive HTTP timeout, in seconds, for Microsoft API calls made by live adapters/token exchange code. |

Live mode validation requires `LANGFLOW_MICROSOFT_CLIENT_ID`, `LANGFLOW_MICROSOFT_CLIENT_SECRET`, and `LANGFLOW_MICROSOFT_REDIRECT_URI`. It also requires `LANGFLOW_MICROSOFT_TENANT_ID` when `LANGFLOW_MICROSOFT_TENANT_MODE=tenant`.

## Mock mode setup

Mock mode is for local development, examples, and deterministic tests. It creates fake/mock Microsoft connections and responses without making Microsoft network calls.

Example local environment:

```bash
export LANGFLOW_MICROSOFT_CONNECTOR_ENABLED=true
export LANGFLOW_MICROSOFT_CONNECTOR_MODE=mock
export LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY=fake-local-dev-key
```

In mock mode:

1. `POST /api/v1/microsoft/connections` creates a fake active connection or deterministic authorization response, depending on the backend path under test.
2. Connection IDs and audit/confirmation IDs are local test artifacts only.
3. `MockMicrosoftConnectorClient` in `mock_client.py` can be used by component tests to avoid backend startup.
4. Mock adapters return deterministic payloads for registered operations and should cover every operation declared with `supports_mock=True`.
5. OAuth token endpoints and Microsoft APIs are not called.

## Live mode setup

Live mode uses Microsoft Entra OAuth and live Microsoft service adapters.

1. Create or choose a Microsoft Entra application registration.
2. Configure the Entra app as a confidential client with a backend-held client secret.
3. Add API permissions matching the operation registry `required_scopes` values for the operations/components you intend to expose.
4. Register the redirect URI exactly as the backend callback URL, for example `https://<host>/api/v1/microsoft/oauth/callback` for deployed environments or `http://localhost:7860/api/v1/microsoft/oauth/callback` for local development.
5. Choose tenant mode:
   - `common` allows Microsoft personal and organizational account routing where supported by the operation set and tenant policy.
   - `organizations` restricts OAuth routing to organizational tenants.
   - `tenant` routes OAuth and token exchange through a specific tenant and requires `LANGFLOW_MICROSOFT_TENANT_ID`.
6. Set `LANGFLOW_MICROSOFT_CONNECTOR_MODE=live`, enable the connector, and provide client ID, client secret, redirect URI, state secret, tenant mode, and any tenant allow/block policy.
7. Start Langflow and create a connection. The returned authorization URL sends the browser to Microsoft. Microsoft redirects back to `/api/v1/microsoft/oauth/callback` with `code` and `state` query parameters.
8. The OAuth callback validates state, exchanges the authorization code server-side, stores only encrypted refresh token material, updates connection metadata, and returns public connection status.

Live tests must mock Microsoft endpoints with HTTP test doubles; they must not require real tenant credentials or make real Microsoft network calls.

## Connection flow

1. A canvas component or UI page asks the backend to create a Microsoft connection through `/api/v1/microsoft/connections`.
2. The backend validates connector settings and creates a connection record owned by the current user.
3. Mock mode can return an immediately usable fake connection for local testing.
4. Live mode returns an authorization URL that includes a signed state value and requested scopes derived from the operation registry.
5. The user completes Microsoft consent and Microsoft calls `/api/v1/microsoft/oauth/callback`.
6. The callback validates `state`, exchanges the OAuth authorization code, applies tenant policy, stores encrypted refresh-token material, records granted scopes/expiry metadata, and marks the connection active.
7. Status and revoke operations use `/api/v1/microsoft/connections/{connection_id}`. Internal status lookup is available for backend-owned component invocation with the connector key and `X-Langflow-Microsoft-User-Id`; the asserted user must own the connection.

## Invoke flow

1. Application components pass `connection_id`, `operation`, sanitized `params`/`body`, optional operation guardrails, confirmation data, and non-secret `context` to `MicrosoftConnectorClient.invoke(...)`.
2. `MicrosoftConnectorClient` posts the request envelope to `/api/v1/microsoft/invoke` with the internal connector key and asserted user identity header from process configuration.
3. The route validates the internal key, requires `X-Langflow-Microsoft-User-Id`, merges whitelisted non-secret context headers, validates the request schema, enforces connection ownership for that user, and ensures the connector is enabled.
4. The invoke service resolves the operation in `operations.py`, validates optional caller guardrails such as application/service/API family/risk level, verifies connection status and required scopes, and enforces confirmation/destructive-operation policy.
5. If no confirmation is needed, or a valid approved confirmation is supplied, the service selects the adapter by operation service/API family.
6. Live adapters obtain a short-lived access token through backend token services and execute a fixed internal operation mapping. Mock adapters return deterministic data.
7. The response is the standard envelope with `operation`, `ok`, `data`, `requires_confirmation`, `audit_id` when execution reached audited adapter dispatch, sanitized `error`, optional `confirmation`, and metadata. `MicrosoftConnectorClient.invoke(...)` raises `ConnectorConfirmationRequired` for `CONFIRMATION_REQUIRED` envelopes and `ConnectorOperationError` for other `ok=false` envelopes; `raw_invoke(...)` returns the envelope without raising.

## Confirmation flow

High-risk operations use a two-step flow:

1. The first invoke for an operation with `requires_confirmation=True` omits confirmation data.
2. The service computes a stable payload hash, creates a sanitized preview, and returns a `CONFIRMATION_REQUIRED` response with `confirmation.confirmation_id` and `confirmation.payload_hash`.
3. A user or internal caller approves the confirmation through `/api/v1/microsoft/confirmations/{confirmation_id}/approve` or the internal approval route.
4. The component repeats the same invoke with the unchanged params/body and matching confirmation fields.
5. The service verifies connection ownership, operation match, risk level policy, payload hash, approval status, TTL, and single-use state.
6. The confirmation is consumed only when the protected operation proceeds.

Confirmations must not contain raw tokens, encrypted token material, client secrets, connector API keys, or arbitrary sensitive payload fields in previews/context.

## Audit flow

Audit storage records sanitized connector activity for traceability without leaking credentials.

1. The invoke pipeline creates an audit record when execution reaches the adapter stage.
2. Audit context is sanitized before persistence and removes common secret-bearing keys and values.
3. Successful adapter responses mark the audit entry as success and merge sanitized data metadata.
4. Adapter failures mark the audit entry as failure and persist sanitized error metadata.
5. Public audit queries use `/api/v1/microsoft/audit` and support filters such as connection, operation, application, status, limit, cursor, and offset.
6. Internal audit queries use `/api/v1/microsoft/internal/audit` and are scoped by the required asserted internal `X-Langflow-Microsoft-User-Id` header.

## Operation registry

The operation registry is `src/lfx/src/lfx/components/microsoft/connector_service/registry/operations.py`. It is the source of truth for the stable operation contract used by components, backend routes, confirmation policy, adapters, examples, and tests.

Each `OperationSpec` declares:

- `operation`: stable application-level operation name, for example `outlook.search_emails`, `calendar.list_events`, or `dataverse.update_record`. Operation names are the public contract exposed to component teams. Never expose `graph.*`, `dataverse.rows.*`, or other service-level adapter names as public operation names.
- `application`: snake_case machine application value such as `outlook_mail`, `calendar`, `sharepoint`, or `powerbi`.
- `display_name`: human-readable application label such as `Outlook Mail`, `Outlook Calendar`, `SharePoint`, or `Power BI`.
- `service`: connector service family used only for routing and adapter selection.
- `api_family`: Microsoft API family used only for routing and adapter selection.
- `risk_level`: `read`, `write_low`, `write_high`, or `destructive`.
- `phase`: explicit rollout phase for the operation. Do not infer phase from `service`.
- `required_scopes`: Microsoft OAuth scopes required before invocation.
- `description`: short user-facing operation description.
- `supports_mock`: whether deterministic mock execution is supported.
- `requires_confirmation`: whether invoke requires the confirmation flow.
- `request_fields` and `response_fields`: stable field contract for params/body and data examples and validation guardrails.

Existing operation names, required scopes, risk semantics, and field names are user-visible contracts. Append new application-level operations; do not repurpose existing ones. Service/API-family names are internal routing metadata, not component-team contract names.

## How to add a new operation

1. Add an `OperationSpec` entry to `src/lfx/src/lfx/components/microsoft/connector_service/registry/operations.py`.
2. Choose a stable operation name. Do not rename or change shipped operation names.
3. Set the correct `application`, `service`, and `api_family` so route filtering and adapter selection remain accurate.
4. Declare the minimal required Microsoft OAuth scopes in `required_scopes`.
5. Choose the correct `risk_level`. Use `requires_confirmation=True` for `write_high` and `destructive`; `OperationSpec` enforces this policy.
6. Decide whether mock mode is supported with `supports_mock`. If true, update the mock adapter/client behavior so examples and tests can run without Microsoft network calls.
7. Add or update live adapter mapping in the relevant adapter module under `src/lfx/src/lfx/components/microsoft/connector_service/adapters/`. Adapter mappings must use fixed base URLs and registered request fields; they must not accept arbitrary URLs from invoke payloads.
8. Add tests for the registry contract, scope validation, risk/confirmation behavior, mock support, adapter mapping, error handling, and audit sanitization as appropriate. Existing Microsoft connector tests live under `src/lfx/tests/unit/components/microsoft/` and `src/backend/tests/unit/components/microsoft/`.
9. Update examples/docs only with fake IDs and sanitized payloads.

## How application components should use MicrosoftConnectorClient

Application components should call the shared async client in `src/lfx/src/lfx/components/microsoft/connector_client/client.py`. Tests and local examples that do not need backend routing can use `src/lfx/src/lfx/components/microsoft/connector_client/mock_client.py`.

Minimal async example:

```python
from lfx.components.microsoft.connector_client.client import MicrosoftConnectorClient


async def search_emails(connection_id: str, user_id: str, query: str) -> dict:
    client = MicrosoftConnectorClient(
        connector_base_url="http://localhost:7860/api/v1/microsoft",
        connector_api_key="fake-local-dev-key",
        connection_id=connection_id,
        user_id=user_id,
    )
    response = await client.invoke(
        operation="outlook.search_emails",
        params={"top": 10},
        body={"query": query},
        context={"component_id": "outlook_search_component"},
    )
    return response.data
```

Equivalent invoke request JSON:

```json
{
  "operation": "outlook.search_emails",
  "connection_id": "mconn_fake_readme_example_00000000",
  "application": "outlook_mail",
  "service": "graph",
  "api_family": "microsoft_graph",
  "risk_level": "read",
  "required_scopes": ["Mail.Read"],
  "params": {
    "top": 10
  },
  "body": {
    "query": "Quarterly planning"
  },
  "context": {
    "component_id": "outlook_search_component"
  }
}
```

For high-risk operations, catch `ConnectorConfirmationRequired`, send `confirmation.confirmation_id` and `confirmation.payload_hash` through the user approval flow, then repeat the same invoke with the unchanged `params`/`body` and a `confirmation={"confirmation_id": ..., "payload_hash": ...}` value. Component code should pass stable `connection_id`, operation name, sanitized params/body fields, optional non-secret context, and confirmation fields when repeating a confirmed high-risk invoke. Keep route construction, connector headers, envelope validation, confirmation exception mapping, and secret redaction inside the shared client.

## Security rules

- Application components must never directly process OAuth authorization codes, access tokens, refresh tokens, encrypted refresh tokens, client secrets, or token encryption/decryption.
- Application components must pass `connection_id` and invoke registered operations through `MicrosoftConnectorClient`.
- Do not add connector API keys, OAuth client secrets, access tokens, refresh tokens, encrypted refresh tokens, token material, authorization codes, or encryption keys to component inputs, saved flow JSON, payloads, context, audit metadata, logs, exceptions, examples, screenshots, or tests.
- Live adapters must use fixed Microsoft service base URLs and internal operation mappings. They must not derive arbitrary target URLs, hosts, or paths from invoke payloads.
- Confirmation previews and audit context must be sanitized and should include only the minimum non-secret data needed for user approval and troubleshooting.
- Existing operation contracts are backwards-compatibility commitments because saved flows are persistent user artifacts.

## Testing commands

Run the focused Microsoft checks for changes in this area:

```bash
uv run pytest src/backend/tests/unit/components/microsoft/test_examples_parse.py
uv run ruff check src/lfx/src/lfx/components/microsoft
uv run pytest src/lfx/tests/unit/components/microsoft/connector_service src/lfx/tests/unit/components/microsoft/connector_client
```

Additional backend route/service coverage that is often useful:

```bash
uv run pytest src/backend/tests/unit/api/v1/test_microsoft_invoke_route.py src/backend/tests/unit/api/v1/test_microsoft_connections_routes.py src/backend/tests/unit/api/v1/test_microsoft_confirmation_routes.py src/backend/tests/unit/api/v1/test_microsoft_audit_routes.py
uv run pytest src/backend/tests/unit/components/microsoft
```
