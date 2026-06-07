---
title: Microsoft Connector Service
description: Team-developer guide for Microsoft Connector Service architecture, routes, lifecycles, operation metadata, audit constraints, and security rules.
slug: /microsoft-connector-service
---

The **Microsoft Connector Service** is the backend-owned execution contract for Microsoft connector components.
It keeps Microsoft OAuth, token storage, operation policy, confirmation state, adapter dispatch, and audit records
outside application components while giving component teams a stable `connection_id` + registered operation interface.

This page is for Langflow component, frontend, backend-route, and adapter teams that build Microsoft bundle tools.
End-user component docs should describe user-visible component inputs and outputs only; they must not copy internal
connector keys, OAuth details, token material, or private service headers from this guide.

:::info Safe examples only
Examples on this page use fake connection IDs, fake confirmation IDs, fake hashes, fake API keys, and test-domain
email addresses. Do not put real access tokens, refresh tokens, encrypted token values, authorization codes, client
secrets, production internal API keys, tenant secrets, or encryption keys in docs, saved flows, logs, audit context,
fixtures, or tests.
:::

## Related source and team guides

Use these files as the implementation references when building or reviewing Microsoft connector work:

- `src/lfx/src/lfx/components/microsoft/README.md`
- `src/lfx/src/lfx/components/microsoft/connector_client/client.py`
- `src/lfx/src/lfx/components/microsoft/connector_service/registry/operations.py`
- [Microsoft bundle development guide](./microsoft-bundle-development.md).

## Architecture overview for component teams

Microsoft connector features are intentionally split across layers so canvas components stay token-blind and
backwards-compatible:

1. **Application components** collect user-visible inputs such as `connection_id`, operation-specific fields, and
   non-secret context. They call the shared connector client instead of implementing OAuth, token refresh, Microsoft
   API calls, confirmation persistence, or audit persistence.
2. **`MicrosoftConnectorClient`** is the component-facing async client in `connector_client/client.py`. It builds
   connector requests, attaches the internal connector header only in backend/server-side code, validates response
   envelopes, normalizes confirmation-required responses, and redacts connector errors for component callers.
3. **Backend routes** are mounted under `/api/v1/microsoft`. User-facing connection, confirmation, and audit routes
   use normal Langflow authentication. Internal operation routes use connector-owned service headers and the
   `LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY` deployment setting.
4. **Connector service logic** owns OAuth callback processing, tenant policy, connection state, permission checks,
   invoke policy, confirmation enforcement, token crypto integration points, repository access, adapter selection,
   and audit creation.
5. **Operation registry** is the stable contract for operation names, services, API families, rollout phases, risk
   levels, required scopes, mock support, confirmation requirements, request fields, and response fields.
6. **Adapters** execute registered operations. Mock adapters return deterministic local responses. Live adapters map
   registry operations to fixed Microsoft service routes and must never accept arbitrary target URLs from invoke
   payloads.
7. **Audit and confirmation storage** records sanitized execution state. It must never store OAuth token material,
   connector API keys, client secrets, bearer headers, or unsanitized payload previews.

Component teams should treat the connector service as the only Microsoft integration boundary. If a component needs a
new Microsoft capability, add or reuse an operation in the registry and call it through the shared client; do not add
hidden component-side OAuth or direct Microsoft SDK calls.

## Route base

The Microsoft connector router is mounted under this base path:

```text
/api/v1/microsoft
```

Important routes under that base are:

| Lifecycle | Route | Auth boundary | Purpose |
| --- | --- | --- | --- |
| Health | `GET /health` | None beyond deployment routing | Lightweight service health response. |
| Registry | `GET /operations` | Internal connector key | Discover stable operation metadata. |
| Connection | `POST /connections` | Current Langflow user | Start a connection authorization session. |
| Connection | `GET /oauth/callback` | OAuth `code` and `state` | Complete live-mode OAuth callback. |
| Connection | `GET /connections/{connection_id}` | Current Langflow user | Read user-scoped connection status. |
| Connection | `GET /internal/connections/{connection_id}` | Internal connector key + user header | Read status for a component-owned user context. |
| Connection | `DELETE /connections/{connection_id}` | Current Langflow user | Revoke/disconnect a connection. |
| Invoke | `POST /invoke` | Internal connector key | Invoke a registered Microsoft operation. |
| Confirmation | `POST /confirmations` | Current Langflow user | Create a confirmation record for an exact payload hash. |
| Confirmation | `POST /confirmations/{confirmation_id}/approve` | Current Langflow user | Approve a pending confirmation. |
| Confirmation | `GET /confirmations/{confirmation_id}` | Current Langflow user | Read confirmation state. |
| Confirmation | `POST /internal/confirmations` | Internal connector key + user header | Create a user-scoped confirmation from server-side component flow. |
| Confirmation | `POST /internal/confirmations/{confirmation_id}/approve` | Internal connector key + user header | Approve a user-scoped confirmation from server-side component flow. |
| Audit | `GET /audit` | Current Langflow user | List sanitized audit events. |
| Audit | `GET /internal/audit` | Internal connector key + user header | List sanitized user-scoped audit events for component tooling. |

The internal connector key is sent with this header only from trusted server-side code:

```http
X-Langflow-Microsoft-Connector-Key: fake-ms-connector-api-key
```

Internal user-scoped routes also require an asserted user header:

```http
X-Langflow-Microsoft-User-Id: 00000000-0000-0000-0000-000000000000
```

## Mock mode and live mode setup

`MicrosoftConnectorSettings` reads environment variables with the `LANGFLOW_MICROSOFT_` prefix.

### Mock mode

Use mock mode for local component development, examples, and deterministic tests that should not contact Microsoft.
Mock mode still exercises connector contracts, registered operation names, risk metadata, confirmation behavior, and
sanitized response envelopes.

Minimum setup:

```bash
LANGFLOW_MICROSOFT_CONNECTOR_ENABLED=true
LANGFLOW_MICROSOFT_CONNECTOR_MODE=mock
LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY=fake-local-ms-connector-key
LANGFLOW_MICROSOFT_OAUTH_STATE_SECRET=fake-local-oauth-state-secret
```

Mock-mode team rules:

- Prefer mock mode for docs, fixtures, and component unit tests.
- Use fake `connection_id`, `confirmation_id`, `payload_hash`, `audit_id`, tenant, and user values.
- Do not include raw or encrypted token material, even when a test name says it is a fake token.
- Verify the registry entry has `supports_mock: true` before depending on mock execution.

### Live mode

Use live mode only in a configured backend environment that owns OAuth client credentials, redirect URI registration,
tenant policy, token encryption integration, and connector service secrets.

Minimum setup:

```bash
LANGFLOW_MICROSOFT_CONNECTOR_ENABLED=true
LANGFLOW_MICROSOFT_CONNECTOR_MODE=live
LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY=fake-docs-only-replace-in-deployment
LANGFLOW_MICROSOFT_OAUTH_STATE_SECRET=fake-docs-only-replace-in-deployment
LANGFLOW_MICROSOFT_CLIENT_ID=00000000-0000-0000-0000-000000000000
LANGFLOW_MICROSOFT_CLIENT_SECRET=fake-docs-only-replace-in-deployment
LANGFLOW_MICROSOFT_REDIRECT_URI=https://langflow.example.test/api/v1/microsoft/oauth/callback
LANGFLOW_MICROSOFT_TENANT_MODE=organizations
```

Optional live-mode policy settings include:

- `LANGFLOW_MICROSOFT_TENANT_MODE=common|organizations|tenant`
- `LANGFLOW_MICROSOFT_TENANT_ID=00000000-0000-0000-0000-000000000000` when tenant mode is `tenant`
- `LANGFLOW_MICROSOFT_ALLOWED_TENANTS=tenant-a,tenant-b`
- `LANGFLOW_MICROSOFT_BLOCKED_TENANTS=tenant-c`
- `LANGFLOW_MICROSOFT_CONFIRMATION_TTL_SECONDS=600`
- `LANGFLOW_MICROSOFT_OAUTH_STATE_TTL_SECONDS=600`
- `LANGFLOW_MICROSOFT_HTTP_TIMEOUT_SECONDS=30`
- `LANGFLOW_MICROSOFT_DESTRUCTIVE_OPERATIONS_ENABLED=false`

Live-mode team rules:

- Register the exact redirect URI with the Microsoft app registration before testing OAuth.
- Keep OAuth client credentials, connector keys, and token crypto configuration in deployment secrets only.
- Do not pass the connector internal API key to the frontend or persist it in saved flow JSON.
- Keep destructive operations disabled unless a deployment explicitly approves them and the UI has a user-visible
  confirmation step.

## Connection lifecycle

### 1. Create connection

A user-authenticated route starts the Microsoft connection flow:

```http
POST /api/v1/microsoft/connections
Content-Type: application/json
```

```json
{
  "service": "graph",
  "tenant_id": "tenant_fake_doc_example",
  "requested_scopes": ["User.Read", "Mail.Read"],
  "redirect_uri": "https://langflow.example.test/api/v1/microsoft/oauth/callback",
  "metadata": {
    "source": "microsoft_component_settings"
  }
}
```

The response contains public connection state and, when authorization is still required, an `authorization_url`:

```json
{
  "connection_id": "mconn_fake_doc_example_00000000",
  "service": "graph",
  "status": "pending",
  "tenant_id": "tenant_fake_doc_example",
  "granted_scopes": [],
  "expires_at": null,
  "revoked_at": null,
  "last_refreshed_at": null,
  "authorization_url": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize?client_id=00000000-0000-0000-0000-000000000000&state=state_fake_doc_example"
}
```

Component teams should store and pass only `connection_id` as the durable component input. Do not store the OAuth
state, authorization code, access token, refresh token, encrypted refresh token, or connector key in component inputs.

### 2. OAuth callback in live mode

In live mode, Microsoft redirects back to the backend callback route after the user authorizes requested scopes:

```http
GET /api/v1/microsoft/oauth/callback?code=oauth_code_fake_doc_example&state=state_fake_doc_example
```

The backend validates state, exchanges the code, persists encrypted refresh-token metadata through backend-owned
crypto integration, records public connection fields, and returns sanitized state:

```json
{
  "connection_id": "mconn_fake_doc_example_00000000",
  "service": "graph",
  "status": "active",
  "tenant_id": "tenant_fake_doc_example",
  "granted_scopes": ["User.Read", "Mail.Read"],
  "expires_at": "2026-06-06T15:00:00Z",
  "revoked_at": null,
  "last_refreshed_at": "2026-06-06T14:00:00Z",
  "authorization_url": null
}
```

Application components must not handle callback `code` or `state` values. The callback belongs to the backend route.

### 3. Status

User-facing status route:

```http
GET /api/v1/microsoft/connections/mconn_fake_doc_example_00000000
```

Internal server-side component tooling can use the internal route through `MicrosoftConnectorClient`:

```http
GET /api/v1/microsoft/internal/connections/mconn_fake_doc_example_00000000
X-Langflow-Microsoft-Connector-Key: fake-ms-connector-api-key
X-Langflow-Microsoft-User-Id: 00000000-0000-0000-0000-000000000000
```

Status responses are sanitized and include `pending`, `active`, `expired`, `revoked`, or `failed` state. They do not
return token material.

### 4. Revoke or disconnect

A user can revoke/disconnect a connection with:

```http
DELETE /api/v1/microsoft/connections/mconn_fake_doc_example_00000000
```

The service marks the connection revoked, removes or invalidates token usability through repository policy, and returns
sanitized connection state:

```json
{
  "connection_id": "mconn_fake_doc_example_00000000",
  "service": "graph",
  "status": "revoked",
  "tenant_id": "tenant_fake_doc_example",
  "granted_scopes": ["User.Read", "Mail.Read"],
  "expires_at": null,
  "revoked_at": "2026-06-06T16:00:00Z",
  "last_refreshed_at": "2026-06-06T14:00:00Z",
  "authorization_url": null
}
```

After revocation, component invocations should surface a connection-status error and guide users to reconnect instead
of retrying with hidden token refresh logic.

## Invoke lifecycle

All component operation execution goes through:

```http
POST /api/v1/microsoft/invoke
Content-Type: application/json
X-Langflow-Microsoft-Connector-Key: fake-ms-connector-api-key
```

The invoke route accepts a registered `operation`, a `connection_id`, optional registry metadata copied from discovery,
sanitized `params`/`body`, optional non-secret `context`, and optional `confirmation` for confirmed retries.

### Low-risk and read operations

Read operations and low-risk writes do not require a two-step confirmation unless the registry marks the operation as
confirmation-protected. The service validates the operation, connection, tenant policy, required scopes, and adapter
support before dispatch.

```json
{
  "operation": "outlook.search_emails",
  "connection_id": "mconn_fake_doc_example_00000000",
  "application": "outlook_mail",
  "service": "graph",
  "api_family": "microsoft_graph",
  "risk_level": "read",
  "params": {
    "top": 10,
    "select": "id,subject,from,receivedDateTime,webLink"
  },
  "body": {
    "query": "Quarterly planning"
  },
  "context": {
    "flow_id": "flow_fake_doc_example",
    "session_id": "session_fake_doc_example",
    "component_id": "microsoft_profile_component",
    "tool": "read_profile"
  }
}
```

Successful response:

```json
{
  "operation": "outlook.search_emails",
  "ok": true,
  "audit_id": "maudit_fake_doc_example_00000000",
  "data": {
    "id": "user_fake_doc_example",
    "displayName": "Ada Lovelace",
    "mail": "ada@example.test"
  },
  "error": null,
  "confirmation": null,
  "metadata": {}
}
```

### High-risk operations

High-risk operations are registry operations with `risk_level: "write_high"` or `risk_level: "destructive"`.
They should also have `requires_confirmation: true`. Destructive operations are additionally blocked by default when
`LANGFLOW_MICROSOFT_DESTRUCTIVE_OPERATIONS_ENABLED=false`.

Component teams must design a user-visible review step for high-risk operations. Do not hide confirmation creation or
approval inside automatic retries.

### Confirmation-required response

The first invoke of a confirmation-protected operation returns `ok: false`, a stable `CONFIRMATION_REQUIRED`
error, and a confirmation object tied to the exact payload hash. Adapter execution does not happen yet, so
`audit_id` can be `null`.

```json
{
  "operation": "calendar.create_event",
  "connection_id": "mconn_fake_doc_example_00000000",
  "application": "calendar",
  "service": "graph",
  "api_family": "microsoft_graph",
  "risk_level": "write_high",
  "body": {
    "calendar_id": "primary",
    "subject": "Project update",
    "start": {"dateTime": "2026-06-06T15:00:00", "timeZone": "UTC"},
    "end": {"dateTime": "2026-06-06T16:00:00", "timeZone": "UTC"},
    "body": {"contentType": "text", "content": "This fake example contains no token material."}
  }
}
```

```json
{
  "operation": "calendar.create_event",
  "ok": false,
  "audit_id": null,
  "data": {},
  "error": {
    "code": "CONFIRMATION_REQUIRED",
    "message": "Microsoft operation requires confirmation.",
    "details": {
      "confirmation_id": "mconf_fake_doc_example_00000000"
    }
  },
  "confirmation": {
    "confirmation_id": "mconf_fake_doc_example_00000000",
    "status": "pending",
    "payload_hash": "payload_hash_fake_doc_example",
    "expires_at": "2026-06-06T14:10:00Z",
    "approved_at": null,
    "consumed_at": null,
    "message": "User approval is required before this operation can execute."
  },
  "metadata": {}
}
```

### Confirmed retry

After a user approves the confirmation, retry the same operation with the unchanged params/body and matching confirmation
fields:

```json
{
  "operation": "calendar.create_event",
  "connection_id": "mconn_fake_doc_example_00000000",
  "body": {
    "calendar_id": "primary",
    "subject": "Project update",
    "start": {"dateTime": "2026-06-06T15:00:00", "timeZone": "UTC"},
    "end": {"dateTime": "2026-06-06T16:00:00", "timeZone": "UTC"},
    "body": {"contentType": "text", "content": "This fake example contains no token material."}
  },
  "confirmation": {
    "confirmation_id": "mconf_fake_doc_example_00000000",
    "payload_hash": "payload_hash_fake_doc_example"
  }
}
```

Successful confirmed response:

```json
{
  "operation": "calendar.create_event",
  "ok": true,
  "audit_id": "maudit_fake_doc_example_00000001",
  "data": {
    "event": {"id": "event_fake_doc_example"}
  },
  "error": null,
  "confirmation": null,
  "metadata": {}
}
```

Confirmations are one-time use. If the payload changes, the confirmation expires, the operation differs, or the
confirmation was already consumed, the service rejects the invocation and the component must request a new
user-visible confirmation.

## Audit lifecycle and sanitized audit constraints

The connector service creates audit records around adapter execution and exposes sanitized audit views through:

```http
GET /api/v1/microsoft/audit?connection_id=mconn_fake_doc_example_00000000&operation=outlook.search_emails&limit=100
```

Internal tooling should use the user-scoped internal audit route through the connector client:

```http
GET /api/v1/microsoft/internal/audit?operation=outlook.search_emails&status=succeeded&limit=100
X-Langflow-Microsoft-Connector-Key: fake-ms-connector-api-key
X-Langflow-Microsoft-User-Id: 00000000-0000-0000-0000-000000000000
```

Audit filters include `connection_id`, `operation`, `application`, `status`, `limit`, `cursor`, and `offset`.
Returned audit records contain correlation fields such as `audit_id`, `connection_id`, `user_id`, `tenant_id`,
`application`, `operation`, `service`, `api_family`, `risk_level`, `status`, `request_hash`, `response_status`,
`error_code`, `error_message`, sanitized `context`, and `created_at`.

Sanitized audit constraints:

- Audit context may include non-secret troubleshooting data such as flow, session, component, tool, request, tenant,
  and workspace identifiers.
- Audit context and error text must be sanitized before storage and again before response serialization.
- Audit records may store request hashes and sanitized result/error summaries, not raw payloads that contain user
  secrets or OAuth material.
- Validation, connection-policy, permission, and confirmation failures can happen before adapter execution and may
  return `audit_id: null`.
- Once a `started` audit exists for adapter dispatch, success and controlled failure responses should carry the same
  `maudit_...` ID for operator correlation.
- Never log or persist access tokens, refresh tokens, encrypted refresh-token material, bearer authorization headers,
  Microsoft client secrets, connector internal API keys, OAuth authorization codes, or encryption keys.

## Operation registry discovery

Discover registered operations before adding tools or changing existing component behavior:

```http
GET /api/v1/microsoft/operations?application=calendar&service=graph&api_family=microsoft_graph&risk_level=write_high&phase=phase_1
X-Langflow-Microsoft-Connector-Key: fake-ms-connector-api-key
```

The response is an object with an `operations` array:

```json
{
  "operations": [
    {
      "operation": "calendar.create_event",
      "application": "calendar",
      "service": "graph",
      "api_family": "microsoft_graph",
      "risk_level": "write_high",
      "phase": "phase_1",
      "required_scopes": ["Calendars.ReadWrite"],
      "supports_mock": true,
      "requires_confirmation": true,
      "description": "Create an Outlook calendar event.",
      "request_fields": ["calendar_id", "subject", "start", "end", "attendees", "body", "location"],
      "response_fields": ["event"]
    }
  ]
}
```

Supported filters are `application`, `service`, `api_family`, `risk_level`, and `phase`.

How teams should use operation metadata before adding tools:

1. **Search the registry first.** Reuse an existing `operation` when the semantics, scopes, risk level, request fields,
   and response fields already match the tool you need.
2. **Treat operation names as stable user contracts.** Do not rename, repurpose, or narrow a shipped operation because
   saved flows can persist operation names and payload fields.
3. **Copy metadata into component defaults and tests.** Components should align labels, descriptions, expected payload
   fields, and response handling with `description`, `request_fields`, and `response_fields`.
4. **Use `required_scopes` for connection UX.** Request only the minimal scopes needed by the selected operations.
5. **Use `risk_level` and `requires_confirmation` for UI affordances.** High-risk and destructive operations need a
   visible confirmation experience before confirmed retry.
6. **Use `supports_mock` for local tests.** Do not promise deterministic mock behavior for an operation that does not
   support mock execution.
7. **Append new operations deliberately.** If no existing operation matches, add a new `OperationSpec`, adapter mapping,
   mock behavior where appropriate, tests, and sanitized docs/examples.

## Security rules

These rules are non-negotiable for component, frontend, backend, adapter, docs, and test changes:

- **No direct OAuth/token handling in application components.** Components must not process authorization codes,
  OAuth state secrets, access tokens, refresh tokens, encrypted refresh tokens, token expiry refresh flows, client
  secrets, or token crypto.
- **No direct Microsoft API calls from components.** Components invoke registered operations through
  `MicrosoftConnectorClient`; adapters own fixed Microsoft service mappings.
- **No connector internal API key in frontend, saved flow JSON, logs, or docs.** The connector key is a deployment
  secret for trusted server-side calls only. Docs and tests may use clearly fake placeholder values.
- **No raw or encrypted token material in examples/tests.** Do not include strings that represent access tokens,
  refresh tokens, encrypted token blobs, bearer authorization headers, authorization codes, client secrets, or token
  material in request/response examples or fixtures.
- **No arbitrary live adapter URLs.** Live adapters must use registered operation mappings and fixed Microsoft service
  bases; payloads must not choose arbitrary hosts, paths, or full URLs.
- **Sanitize previews, context, errors, and logs.** Confirmation previews and audit context should contain only the
  minimum non-secret data needed for user approval and troubleshooting.
- **Keep destructive operations policy-bound.** Delete-style operations require confirmation and remain blocked unless
  the deployment explicitly enables destructive operations.
- **Preserve compatibility.** Operation names, input names, output fields, required scopes, risk semantics, and
  confirmation behavior are part of the saved-flow contract once shipped.
