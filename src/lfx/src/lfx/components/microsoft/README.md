# Microsoft Connector Components

Development branch: ms-connector

Service route base: `/api/v1/microsoft`

## Development rules

- Components must call Connector Service via `connection_id`.
- No refresh token in flow JSON.
- Mock mode is required for parallel component development.


## Environment variables

All connector deployment settings use the `LANGFLOW_MICROSOFT_` prefix and are loaded by
`MicrosoftConnectorSettings` in `connector_service/settings.py`. Secrets listed here are process
configuration only; they must not be copied into flow JSON, mock fixtures, audit metadata, or logs.

| Environment variable | Required | Description |
|---|---:|---|
| `LANGFLOW_MICROSOFT_CONNECTOR_ENABLED` | No | Enables connector service execution when set to `true`. Disabled deployments should reject connector operations before service logic runs. |
| `LANGFLOW_MICROSOFT_CONNECTOR_MODE` | No | Connector execution mode: `mock` for local/component development or `live` for Microsoft OAuth-backed calls. Defaults to `mock`. |
| `LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY` | Yes for protected internal routes | Shared secret accepted only through `X-Langflow-Microsoft-Connector-Key` for backend-internal connector route calls. Never log this value. |
| `LANGFLOW_MICROSOFT_CLIENT_ID` | Live mode | Microsoft Entra application client ID used for OAuth. |
| `LANGFLOW_MICROSOFT_CLIENT_SECRET` | Live mode | Microsoft Entra application client secret. Never log this value or store it in flow JSON. |
| `LANGFLOW_MICROSOFT_TENANT_MODE` | No | OAuth tenant authority mode: `common`, `organizations`, or `tenant`. Defaults to `common`. |
| `LANGFLOW_MICROSOFT_TENANT_ID` | When `TENANT_MODE=tenant` | Single Microsoft tenant ID used by live OAuth when tenant mode is `tenant`. |
| `LANGFLOW_MICROSOFT_REDIRECT_URI` | Live mode | OAuth redirect URI registered for the Microsoft Entra application. |
| `LANGFLOW_MICROSOFT_ALLOWED_TENANTS` | No | Comma-separated tenant allowlist. Empty means all tenants are allowed unless blocked. Values are trimmed and compared case-insensitively. |
| `LANGFLOW_MICROSOFT_BLOCKED_TENANTS` | No | Comma-separated tenant blocklist. Blocklist entries take precedence over the allowlist. |
| `LANGFLOW_MICROSOFT_CONFIRMATION_TTL_SECONDS` | No | Lifetime, in seconds, for high-risk operation confirmation records. Defaults to `600`. |
| `LANGFLOW_MICROSOFT_HTTP_TIMEOUT_SECONDS` | No | Timeout, in seconds, for outbound Microsoft service requests. Defaults to `30.0`. |


## Connection creation flow

Clients create Microsoft connector authorizations through the backend route wrapper:

```http
POST /api/v1/microsoft/connections
```

The request creates a `MicrosoftConnection` record for the authenticated Langflow user and returns a
public connection response that never contains token material. The response shape depends on connector
mode:

- **Mock mode** (`LANGFLOW_MICROSOFT_CONNECTOR_MODE=mock`) returns a deterministic active connection
  immediately. No browser redirect or Microsoft OAuth exchange is required.
- **Live mode** (`LANGFLOW_MICROSOFT_CONNECTOR_MODE=live`) returns a pending connection plus an
  `authorization_url`. The client must send the user to that URL to complete Microsoft consent.

Components and UI code should persist and pass only the returned `connection_id`. Do not store OAuth codes,
access tokens, refresh tokens, encrypted refresh tokens, or client secrets in flow JSON.

## Mock mode flow

Mock mode is the default development flow for Microsoft canvas components and route tests that should not
depend on a Microsoft tenant. Required settings are:

```bash
export LANGFLOW_MICROSOFT_CONNECTOR_ENABLED=true
export LANGFLOW_MICROSOFT_CONNECTOR_MODE=mock
export LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY="replace-with-local-dev-secret"
```

Mock mode intentionally does not require `LANGFLOW_MICROSOFT_CLIENT_ID`,
`LANGFLOW_MICROSOFT_CLIENT_SECRET`, `LANGFLOW_MICROSOFT_REDIRECT_URI`, or tenant allowlist settings. When a
client calls `POST /api/v1/microsoft/connections`, the service creates a deterministic mock connection with
`status=active`, grants the requested scopes, omits `authorization_url`, and returns a stable
`mconn_mock_...` style connection identifier. Mock mode must not call Microsoft authorization, token, Graph,
Power BI, Fabric, or Dataverse network endpoints.

The mock adapter supports every operation in the registry without calling the Microsoft network. Its response
shape is allow-listed by each operation's `OperationSpec.response_fields`; until a separate Phase 1/2/3
Confluence schema source is committed to this repo, those registry fields are the mock adapter's source of
truth. This lets app teams develop components without a Microsoft tenant by using a mock `connection_id` with
`/invoke`.

## Live OAuth flow

Live mode uses Microsoft Entra OAuth and requires deployment-owned process settings:

```bash
export LANGFLOW_MICROSOFT_CONNECTOR_ENABLED=true
export LANGFLOW_MICROSOFT_CONNECTOR_MODE=live
export LANGFLOW_MICROSOFT_CLIENT_ID="<entra-application-client-id>"
export LANGFLOW_MICROSOFT_CLIENT_SECRET="<entra-application-client-secret>"
export LANGFLOW_MICROSOFT_REDIRECT_URI="https://<langflow-host>/api/v1/microsoft/oauth/callback"
export LANGFLOW_MICROSOFT_TENANT_MODE="common" # common, organizations, or tenant
# Required only when LANGFLOW_MICROSOFT_TENANT_MODE=tenant:
export LANGFLOW_MICROSOFT_TENANT_ID="<tenant-id>"
```

Optional `LANGFLOW_MICROSOFT_ALLOWED_TENANTS` and `LANGFLOW_MICROSOFT_BLOCKED_TENANTS` values constrain
which Microsoft tenants can complete authorization. The blocklist wins over the allowlist.

Live sequence:

1. The authenticated client calls `POST /api/v1/microsoft/connections` with the requested Microsoft service,
   tenant, and scopes.
2. Langflow creates a pending connection and returns an `authorization_url` for the Microsoft authorization
   endpoint.
3. The browser redirects the user to the returned Microsoft authorization URL.
4. After consent, Microsoft redirects the browser to `/api/v1/microsoft/oauth/callback` with `code` and
   `state` query parameters.
5. The callback validates `state`, exchanges `code` with Microsoft's token endpoint, stores only the
   encrypted refresh token, updates connection metadata, and activates the connection.
6. The callback response returns public connection state such as `connection_id`, `status`,
   `granted_scopes`, and refresh timestamps, but never raw or encrypted token material.

For operation execution, the live adapter receives a short-lived access token from the token service. It does
not read an arbitrary URL or path from the invoke payload. A registered operation without a live adapter mapping
returns the controlled `OPERATION_NOT_IMPLEMENTED` error.

Live tests must mock the Microsoft token endpoint with `respx` and `httpx`; they must not perform real
Microsoft network calls or require live tenant credentials.

### Adding live operation mappings safely

When implementing a registered operation in live mode:

- Add the operation only to the internal mapping of its corresponding adapter.
- Keep the adapter base URL fixed; never derive it from invoke payload data.
- Build path templates only from request fields declared by the operation registry.
- Add tests for HTTP 429 responses, `httpx` errors, the `Authorization` header, and the absence of token leaks.
- Keep the mock adapter covering every operation in the registry.

## Invoke operation contract

Internal connector callers execute registered Microsoft operations through the invoke route:

```http
POST /api/v1/microsoft/invoke
Content-Type: application/json
X-Langflow-Microsoft-Connector-Key: fake-local-dev-key
```

The submitted key must match `LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY`. The key is a deployment-owned
shared secret for backend-internal route calls only; never place it in a flow, component input, audit context,
example payload, or log line.

Request body:

```json
{
  "operation": "graph.me.get",
  "connection_id": "mconn_fake_doc_example_00000000",
  "application": "Microsoft Graph",
  "service": "graph",
  "api_family": "microsoft_graph",
  "risk_level": "read",
  "payload": {},
  "context": {
    "flow_id": "flow_fake_doc_example",
    "session_id": "session_fake_doc_example",
    "component_id": "component_fake_doc_example"
  }
}
```

Response body:

```json
{
  "operation": "graph.me.get",
  "success": true,
  "audit_id": "maudit_fake_doc_example_00000000",
  "result": {
    "id": "user_fake_doc_example",
    "displayName": "Ada Lovelace",
    "mail": "ada@example.test"
  },
  "error": null,
  "confirmation": null,
  "metadata": {}
}
```

The optional `application`, `service`, `api_family`, and `risk_level` fields are caller-side guardrails. If
present, they must match the registered operation metadata or the service returns `INVALID_INPUT`. Responses
are sanitized before leaving the route and must not contain raw access tokens, refresh tokens, encrypted token
material, client secrets, or internal API keys. Validation, connection-policy, permission, and confirmation failures
happen before adapter dispatch and return `audit_id: null`; after the service creates a `started` audit, every
execution result includes the corresponding `maudit_...` ID.

### Invoke context header fallback

Invoke callers may provide non-secret runtime context in the body or in whitelisted headers. Body `context`
values take priority. Missing values can be filled from:

- `X-Langflow-Microsoft-Tenant-Id`
- `X-Langflow-Microsoft-User-Id`
- `X-Langflow-Correlation-Id`
- `X-Request-Id`
- `X-JAI-Flow-Id`
- `X-JAI-Session-Id`
- `X-JAI-Component`
- `X-JAI-Tool`

Do not send bearer tokens, refresh tokens, API keys, or client secrets through these context headers.

### High-risk confirmation through invoke

`write_high` operations require a two-step invoke flow. The first call omits `confirmation`, returns
`CONFIRMATION_REQUIRED`, and creates a sanitized preview tied to the exact payload hash:

```json
{
  "operation": "graph.mail.send",
  "success": false,
  "audit_id": null,
  "result": {},
  "error": {
    "code": "CONFIRMATION_REQUIRED",
    "message": "Microsoft operation requires confirmation.",
    "details": {"confirmation_id": "mconf_fake_doc_example_00000000"}
  },
  "confirmation": {
    "confirmation_id": "mconf_fake_doc_example_00000000",
    "status": "pending",
    "payload_hash": "payload_hash_fake_doc_example",
    "message": "User approval is required before this operation can execute."
  },
  "metadata": {}
}
```

After the user approves the confirmation, repeat the same operation with the unchanged payload and the
matching confirmation object:

```json
{
  "operation": "graph.mail.send",
  "connection_id": "mconn_fake_doc_example_00000000",
  "payload": {
    "to": ["recipient@example.test"],
    "subject": "Hello",
    "body": "This example contains no token material."
  },
  "confirmation": {
    "confirmation_id": "mconf_fake_doc_example_00000000",
    "payload_hash": "payload_hash_fake_doc_example"
  }
}
```

A valid confirmation is single-use. The invoke workflow consumes it only when the payload hash, operation,
connection, approval state, and expiry all match.

## Shared Connector Client

Microsoft canvas components must use the shared asynchronous connector client instead of constructing
connector HTTP requests themselves. Keep the connector route, header, envelope validation, confirmation
handling, and secret redaction in `MicrosoftConnectorClient`; component code should pass only the stable
`connection_id`, operation name, sanitized payload, and non-secret invoke context.

Do **not** add `connector_api_key` to flow or component inputs. The internal API key is deployment-owned
process configuration and must never be copied into component inputs, saved flow JSON, invoke `context`,
audit metadata, logs, exception messages, mock fixtures, or tool responses. If a component catches a
connector exception, return the exception's sanitized `to_dict()` payload rather than formatting raw request
objects or headers.

Successful component tool responses should return the normalized invoke envelope so downstream nodes can see
`audit_id`, `result`, `metadata`, and the absence or presence of `confirmation` without parsing logs. When a
confirmation is required, return a tool response with `success: false`, the sanitized `audit_id` from the
exception, and the exception's `confirmation` object. The `confirmation` data is intentionally public enough
for the UI or caller to display an approval prompt and must be passed back unchanged after approval; do not
hide it in context or mutate the payload between the preview and confirmed invoke.

`invoke()` accepts the registry guardrails `application`, `service`, `api_family`, `risk_level`, and
`required_scopes`. Components should pass them when they already know the operation contract; the connector
rejects any value that differs from the authoritative registry metadata. A confirmed invocation may pass the
returned confirmation object directly with `confirmation=...`, or use the convenience pair `confirmation_id`
and `payload_hash`. Do not combine the two confirmation forms.

The example below receives `MicrosoftConnectorSettings` from process configuration or dependency injection, not from a
component input.

Minimal asynchronous component helper:

```python
from typing import Any

from lfx.components.microsoft.connector_client import (
    ConnectorConfirmationRequired,
    MicrosoftConnectorClient,
    build_context,
    normalize_tool_response,
)
from lfx.components.microsoft.connector_service.settings import MicrosoftConnectorSettings


def _confirmation_to_dict(exc: ConnectorConfirmationRequired) -> dict[str, Any] | None:
    confirmation = exc.confirmation
    if confirmation is None:
        return None
    if hasattr(confirmation, "model_dump"):
        return confirmation.model_dump(mode="json")
    return dict(confirmation)


async def run_microsoft_operations(
    *,
    connector_base_url: str,
    settings: MicrosoftConnectorSettings,
    connection_id: str,
    user_id: str,
    flow_id: str | None,
    session_id: str | None,
) -> dict[str, Any]:
    context = build_context(
        component_name="MicrosoftGraphMailComponent",
        tool_name="send_mail_preview",
        flow_id=flow_id,
        session_id=session_id,
    )
    if settings.connector_internal_api_key is None:
        raise RuntimeError("Microsoft connector internal API key is not configured.")
    internal_api_key = settings.connector_internal_api_key.get_secret_value()
    client = MicrosoftConnectorClient(
        connector_base_url=connector_base_url,
        connector_api_key=internal_api_key,
        connection_id=connection_id,
        default_context=context,
        user_id=user_id,
    )

    # Read operation: returns a MicrosoftInvokeResponse containing result and audit_id.
    profile_response = await client.invoke(operation="graph.me.get", context=context)

    payload = {
        "to": ["recipient@example.test"],
        "subject": "Hello",
        "body": "This example contains no token material.",
    }
    try:
        # High-risk operation: the first call raises until the user approves the confirmation.
        send_response = await client.invoke(operation="graph.mail.send", body=payload, context=context)
    except ConnectorConfirmationRequired as exc:
        confirmation = _confirmation_to_dict(exc)
        tool_response = {
            "success": False,
            "audit_id": exc.audit_id,
            "error": exc.to_dict(),
            "confirmation": confirmation,
        }
        # Return tool_response to the component/UI here and ask the user to approve the preview.
        # After approval, carry the returned confirmation_id and payload_hash into the next invoke.
        if confirmation is None:
            return tool_response
        approved = await client.approve_confirmation(confirmation["confirmation_id"])
        send_response = await client.invoke(
            operation="graph.mail.send",
            body=payload,
            context=context,
            confirmation_id=approved.confirmation_id,
            payload_hash=approved.payload_hash,
        )

    return {
        "profile": normalize_tool_response(profile_response),
        "send": normalize_tool_response(send_response),
    }
```

Component unit tests should inject `MockMicrosoftConnectorClient` so tests exercise the same registry,
confirmation, and audit response contracts without Microsoft network access or a real connector API key:

```python
import pytest

from lfx.components.microsoft.connector_client import (
    ConnectorConfirmationRequired,
    MockMicrosoftConnectorClient,
    build_context,
    require_confirmation_response,
)


@pytest.mark.asyncio
async def test_component_uses_shared_mock_connector_client() -> None:
    context = build_context("MicrosoftGraphMailComponent", "send_mail_preview", flow_id="flow_test")
    client = MockMicrosoftConnectorClient(
        connector_base_url="http://connector.test/api/v1/microsoft",
        connector_api_key="fake-test-key",
        connection_id="mconn_mock_unit_test",
        default_context=context,
        user_id="user_test",
    )

    read_response = await client.invoke(operation="graph.me.get", context=context)
    assert read_response.audit_id is not None

    payload = {"to": ["recipient@example.test"], "subject": "Hello", "body": "No secrets."}
    with pytest.raises(ConnectorConfirmationRequired) as exc_info:
        require_confirmation_response(
            await client.invoke(operation="graph.mail.send", body=payload, context=context)
        )

    confirmation = exc_info.value.confirmation
    assert confirmation is not None
    approved = await client.approve_confirmation(confirmation.confirmation_id)
    confirmed = await client.invoke(
        operation="graph.mail.send",
        body=payload,
        context=context,
        confirmation_id=approved.confirmation_id,
        payload_hash=approved.payload_hash,
    )
    assert confirmed.success is True
    assert confirmed.audit_id is not None
```

### Destructive operation policy

Destructive operations, such as delete operations, are disabled by default even though their registry entries
also require confirmation. With the default `LANGFLOW_MICROSOFT_DESTRUCTIVE_OPERATIONS_ENABLED=false`, invoke
returns `OPERATION_NOT_ALLOWED` and does not execute the adapter. Enable destructive operations only by
explicit deployment policy and only after the caller has a user-visible confirmation step.

## Route examples

### Create connection

```http
POST /api/v1/microsoft/connections
Content-Type: application/json

{
  "service": "graph",
  "tenant_id": "common",
  "requested_scopes": ["User.Read", "offline_access"]
}
```

Mock response example:

```json
{
  "connection_id": "mconn_mock_...",
  "status": "active",
  "tenant_id": "common",
  "granted_scopes": ["User.Read", "offline_access"],
  "authorization_url": null
}
```

Live response example:

```json
{
  "connection_id": "...",
  "status": "pending",
  "tenant_id": "common",
  "granted_scopes": [],
  "authorization_url": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize?..."
}
```

### Confirm high-risk operations

High-risk operations require a short-lived, one-time confirmation. The confirmation must describe the exact
operation and payload that will be invoked; changing the operation or payload after approval invalidates it.

1. Create the confirmation and include a user-facing preview of the operation:

   ```http
   POST /api/v1/microsoft/confirmations
   Content-Type: application/json

   {
     "connection_id": "mconn_...",
     "operation": "<high-risk-operation>",
     "risk_level": "write_high",
     "payload_hash": "<hash-of-the-exact-operation-payload>",
     "preview": {"summary": "<describe what the operation will change>"}
   }
   ```

2. Present the sanitized `preview` and returned `confirmation_id` to the user before asking for approval.
3. Approve the confirmation:

   ```http
   POST /api/v1/microsoft/confirmations/{confirmation_id}/approve
   ```

4. Invoke the unchanged high-risk operation through its Microsoft component or connector operation request,
   supplying the approved `confirmation_id` and the matching payload hash.

Confirmations expire after `LANGFLOW_MICROSOFT_CONFIRMATION_TTL_SECONDS` (default: `600` seconds). After
the approved operation consumes a confirmation, that confirmation cannot be reused; create and approve a new
confirmation for another invocation.

### Query audit events

Use the audit route to filter Microsoft connector activity by connection, operation, application, or status.
The route supports cursor or offset pagination; do not send both pagination modes in one request.

```http
GET /api/v1/microsoft/audit?connection_id=...
GET /api/v1/microsoft/audit?operation=...&status=success
GET /api/v1/microsoft/audit?application=...&limit=50&offset=0
```

Audit responses are sanitized and never include access tokens, refresh tokens, encrypted token material,
client secrets, or other secrets.

### Complete OAuth callback

```http
GET /api/v1/microsoft/oauth/callback?code=authorization-code&state=opaque-state
```

Successful live callbacks activate the pending connection and return the same public response shape as the
connection status route.

### Get connection status

```http
GET /api/v1/microsoft/connections/{connection_id}
```

Returns public state for the authenticated user's connection, including lifecycle timestamps when available.

### Revoke connection

```http
DELETE /api/v1/microsoft/connections/{connection_id}
```

Marks the connection revoked and returns public revoked state. Revocation responses must also omit token
material.

## Security notes

- API responses must never expose `access_token`, `refresh_token`, `encrypted_refresh_token`,
  `encrypted_token`, or any other raw or encrypted token field.
- Client secrets are process configuration only; never copy them into flow JSON, audit records, mock
  fixtures, logs, or API responses.
- OAuth authorization `code` and `state` values are callback-only inputs and must not be persisted in saved
  flows.
- Live tests must mock Microsoft's token endpoint with `respx`/`httpx` and assert responses do not leak raw
  or encrypted token material.

### Local mock mode example

Use mock mode for local component development and tests that should not depend on a live Microsoft tenant:

```bash
export LANGFLOW_MICROSOFT_CONNECTOR_ENABLED=true
export LANGFLOW_MICROSOFT_CONNECTOR_MODE=mock
export LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY="replace-with-local-dev-secret"
```

Mock mode intentionally does not require OAuth client settings. If you switch to
`LANGFLOW_MICROSOFT_CONNECTOR_MODE=live`, provide the Microsoft Entra client ID, client secret, redirect
URI, and tenant settings required by the deployment.

## Connection lifecycle

Microsoft account authorization is created through the backend route base `/api/v1/microsoft`.
Canvas components should store and pass only the returned `connection_id`; raw access tokens, refresh
tokens, encrypted refresh-token values, and client secrets must stay inside the connector service runtime.

### Create a connection

Authenticated users start setup by calling `POST /api/v1/microsoft/connections` with the target service,
requested OAuth scopes, and an optional tenant or redirect URI override:

```bash
curl -X POST "$LANGFLOW_URL/api/v1/microsoft/connections" \
  -H "Authorization: Bearer $LANGFLOW_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "service": "graph",
    "tenant_id": "common",
    "requested_scopes": ["User.Read", "offline_access"]
  }'
```

The response never contains token material. In live mode it includes a `pending` connection plus an
`authorization_url`; in mock mode it includes an `active` deterministic connection and
`authorization_url: null`.

### Mock mode flow

Mock mode is the default development mode and never calls Microsoft endpoints. The service derives a stable
mock connection ID from the Langflow user, tenant, service, and requested scopes, then returns an active
connection with those scopes granted. Repeating the same setup request returns the same connection ID, which
lets component teams build and test in parallel without a Microsoft tenant.

```bash
export LANGFLOW_MICROSOFT_CONNECTOR_ENABLED=true
export LANGFLOW_MICROSOFT_CONNECTOR_MODE=mock

curl -X POST "$LANGFLOW_URL/api/v1/microsoft/connections" \
  -H "Authorization: Bearer $LANGFLOW_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"service":"graph","tenant_id":"common","requested_scopes":["User.Read"]}'
```

Example response:

```json
{
  "connection_id": "mconn_mock_...",
  "status": "active",
  "tenant_id": "common",
  "granted_scopes": ["User.Read"],
  "authorization_url": null
}
```

### Live OAuth flow

Live mode requires Microsoft Entra OAuth settings and uses signed state bound to the Langflow user,
connection ID, requested scopes, tenant, redirect URI, creation time, and nonce. The nonce and full state are
also hashed into non-secret connection metadata so the callback can reject tampered, expired, or mismatched
state before exchanging the authorization code.

```bash
export LANGFLOW_MICROSOFT_CONNECTOR_ENABLED=true
export LANGFLOW_MICROSOFT_CONNECTOR_MODE=live
export LANGFLOW_MICROSOFT_CLIENT_ID="..."
export LANGFLOW_MICROSOFT_CLIENT_SECRET="..."
export LANGFLOW_MICROSOFT_REDIRECT_URI="https://app.example.com/api/v1/microsoft/oauth/callback"
```

Flow:

1. `POST /api/v1/microsoft/connections` creates a `pending` connection and returns `authorization_url`.
2. The browser opens `authorization_url` and signs in through Microsoft.
3. Microsoft redirects to `GET /api/v1/microsoft/oauth/callback?code=...&state=...`.
4. The callback validates state, exchanges the code with the Microsoft token endpoint, encrypts the returned
   refresh token before database persistence, marks the connection `active`, and returns public connection
   status only.

Callback responses intentionally do not include `access_token`, `refresh_token`, or encrypted token values.
Tests for live token exchange must mock the Microsoft token endpoint with `respx`/`httpx`; unit tests must not
depend on real Microsoft network access.

### Status and disconnect routes

Use the connection status route to check whether the current user still has an active connection:

```bash
curl "$LANGFLOW_URL/api/v1/microsoft/connections/$CONNECTION_ID" \
  -H "Authorization: Bearer $LANGFLOW_TOKEN"
```

Use the delete route to disconnect a connection. The service marks the record `revoked` and returns public
lifecycle metadata only:

```bash
curl -X DELETE "$LANGFLOW_URL/api/v1/microsoft/connections/$CONNECTION_ID" \
  -H "Authorization: Bearer $LANGFLOW_TOKEN"
```

## Secret handling

Refresh tokens and client secrets are secret material. They must never be logged, echoed in errors, written
to audit metadata, committed in mock fixtures, or stored in flow JSON. Persist only encrypted refresh-token
material through the connector token storage path, and pass client secrets only through process environment
configuration.

## Refresh token encryption wiring

The `lfx` connector service exposes `encrypt_refresh_token()` and `decrypt_refresh_token()` as the only
public refresh-token storage helpers. Because `lfx` must remain import-safe without `langflow`, backend
integration code must install the concrete encryption provider before persisting or reading refresh-token
records:

```python
from langflow.services.auth.microsoft_token_crypto import install_microsoft_refresh_token_crypto

install_microsoft_refresh_token_crypto()
```

That installer wires the connector helpers to the existing Langflow auth encryption functions
(`encrypt_api_key` / `decrypt_api_key`) so Microsoft refresh tokens use the same project-managed secret-key
material as other stored credentials. Do not call the connector token helpers with raw refresh tokens in
logs, debug payloads, test names, or exception messages.

## Directory ownership

- `src/lfx/src/lfx/components/microsoft/`: contract, operation registry, connector client, service domain logic, adapters, mock catalog.
- `src/backend/base/langflow/api/v1/microsoft.py`: FastAPI router thin wrapper only, delegating to lfx service code.
- `src/backend/base/langflow/services/database/models/microsoft_connector/`: SQLModel table models only, for backend database model registration.

## Persistence foundation

The connector persists durable authorization metadata, encrypted refresh-token records, operation
confirmations, and audit records. OAuth exchange orchestration lives in the lfx connector service layer.
Domain contracts and repository orchestration stay in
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
- `OperationPhase`: `phase_1`, `phase_2`, `phase_3`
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
- `phase`: one of the stable `OperationPhase` values. Existing registry entries derive this from the service family.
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
