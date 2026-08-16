# Microsoft Connector Components

This package contains the Microsoft connector component surface, the shared connector client, and the backend-owned connector service used by Microsoft application tools.

## Frontend Microsoft Bundle

- Frontend Bundles now include a Microsoft collection.
- Microsoft is the only UI entry point for all Microsoft application components.
- Future Outlook, Calendar, SharePoint, Teams, Excel, To Do, OneDrive, Planner, OneNote, Bookings, PowerPoint, Power BI, Fabric, Dataverse, and Dynamics components must appear under the Microsoft bundle.
- Do not create new top-level frontend bundles for Outlook, OneDrive, Power BI, Fabric, Dataverse, or other Microsoft apps.
- Application component code must live under `src/lfx/src/lfx/components/microsoft/<application>/`.
- The current `MicrosoftConnectorServiceInfo` placeholder only makes the bundle visible and exposes development rules. It returns static bundle metadata only; it does not accept secrets, OAuth codes, tokens, or connector API keys, and it does not call Microsoft or connector service endpoints.
- Its placeholder rule metadata must stay aligned with these canonical rules: application components must live under `src/lfx/src/lfx/components/microsoft/<application>/`, must use `MicrosoftConnectorClient`, and must not handle OAuth, tokens, or direct Microsoft API calls.
- Real application components still need to be implemented later by their owning teams inside their application folders.

## Contract facts

- **Route base:** `/api/v1/microsoft`
- **Development branch:** `ms-connector`
- **Application folder ownership:** each Microsoft application owns its component code under `src/lfx/src/lfx/components/microsoft/<application>/`.
- **Allowed application folders:** `outlook_mail`, `calendar`, `sharepoint`, `teams`, `excel`, `todo`, `onedrive`, `planner`, `onenote`, `bookings`, `powerpoint`, `powerbi`, `fabric`, `dataverse`, and `dynamics`.
- **Service/client infrastructure:** `graph_connection`, `connector_client`, and `connector_service` are connection-management infrastructure, not public application folders.
- **Test mirror:** application tests should mirror that folder under `src/lfx/tests/unit/components/microsoft/<application>/` when they belong to `lfx`, or under the backend test tree when they require backend fixtures.
- **Operation registry scope:** the registry is application-level. Operation names are stable contracts such as `outlook.search_emails`, `calendar.create_event`, and `powerbi.refresh_dataset`.
- **Routing metadata:** `service` and `api_family` are routing metadata for the connector service and adapters. They are not operation names and must not be composed into public names like `graph.*`.

## Package layout

```text
src/lfx/src/lfx/components/microsoft/
├── README.md
├── _shared/                         # Shared enums, schemas, permissions, risk, and errors
├── connector_client/                # Client used by all application tools
├── connector_service/               # Backend-owned routes, registry, adapters, audit, OAuth, confirmations
├── graph_connection/                # Connection-management service/client infrastructure
├── examples/                        # Sanitized example request/response fixtures
└── <application>/                   # Application-owned components and tools, for example outlook_mail/
```

Application teams own only their `<application>/` component folder and tests. Service/client infrastructure folders, including `graph_connection`, are owned by the connector platform. The connector service owns OAuth, token handling, operation registration, confirmation enforcement, audit, routing, and adapter execution.

## Standard invoke request envelope

All operation invokes use this envelope. Application components may omit values that the shared client can fill from constructor defaults, but docs and fixtures should show the full contract.

```json
{
  "connection_id": "mconn_mock_outlook_read_001",
  "service": "graph",
  "application": "outlook_mail",
  "operation": "outlook.search_emails",
  "api_family": "microsoft_graph",
  "risk_level": "read",
  "required_scopes": ["Mail.Read"],
  "params": {
    "folder_id": "inbox",
    "top": 10,
    "select": "message_id,subject,from,received_at,body_preview"
  },
  "body": {
    "query": "contains(subject,'Quarterly planning')"
  },
  "confirmation": null,
  "context": {
    "user_id": "user_mock_001",
    "tenant_id": "tenant_mock_common",
    "workspace_id": "workspace_mock_001",
    "flow_id": "flow_mock_outlook_search",
    "session_id": "session_mock_001",
    "component_id": "component_mock_outlook_search",
    "tool": "outlook_mail_search",
    "request_id": "request_mock_outlook_search_001",
    "mock": true,
    "metadata": {
      "example": true
    }
  }
}
```

Rules:

- Put query-string style controls in `params`.
- Put operation input documents in `body`.
- Do not use `payload` as the top-level invoke field in new examples or tools.
- Do not place OAuth codes, access tokens, refresh tokens, encrypted tokens, connector API keys, or client credentials in any invoke field.

## Standard invoke response envelope

All connector responses use this envelope:

```json
{
  "ok": true,
  "service": "graph",
  "application": "outlook_mail",
  "operation": "outlook.search_emails",
  "api_family": "microsoft_graph",
  "risk_level": "read",
  "data": {
    "messages": [
      {
        "message_id": "mock-message-001",
        "subject": "Quarterly planning",
        "from": {
          "email": "sender@example.invalid",
          "name": "Mock Sender"
        },
        "received_at": "2026-07-01T14:00:00Z",
        "body_preview": "Quarterly planning summary..."
      }
    ],
    "next_link": null
  },
  "requires_confirmation": false,
  "confirmation": null,
  "audit_id": "audit_mock_outlook_search_001",
  "warnings": [],
  "error": null,
  "metadata": {
    "mock": true
  }
}
```

Application tools should read business data from `data`. New docs, examples, and tests must not use root `success` or root `result` response fields.

## Client invoke semantics

`MicrosoftConnectorClient` and `MockMicrosoftConnectorClient` expose the same invoke behavior:

- `raw_invoke(...)` returns the standard `ok`/`data` envelope exactly as the connector service contract defines it. It does not raise business exceptions for `ok=false` responses such as confirmation challenges or input validation failures.
- `invoke(...)` calls `raw_invoke(...)` and returns the `MicrosoftInvokeResponse` only when `ok=true`. When the envelope has `ok=false`, it raises `ConnectorConfirmationRequired` for confirmation challenges (`requires_confirmation=true` or `error.code="CONFIRMATION_REQUIRED"`) and raises `ConnectorOperationError` for other operation failures.
- In tests, prefer `raw_invoke(...)` when asserting the response envelope (`ok`, `data`, `error`, `requires_confirmation`, `confirmation`) and prefer `invoke(...)` when asserting component exception handling.

## Confirmation handshake

High-risk operations are registered with `requires_confirmation=True` and usually `risk_level="write_high"` or `risk_level="destructive"`.

1. The component invokes the operation with the final `params` and `body`.
2. The service validates connection ownership, scopes, risk policy, and operation metadata.
3. The service returns `ok=false`, `requires_confirmation=true`, `error.code="CONFIRMATION_REQUIRED"`, and a `confirmation` object containing `confirmation_id`, `payload_hash`, `expires_at`, and a sanitized message.
4. The UI or agent approval flow asks the user to approve the exact operation details.
5. The component retries the same operation with the same `params` and `body`, plus `confirmation.confirmation_id` and `confirmation.payload_hash`.
6. The service verifies operation match, ownership, approval, TTL, single-use state, and body hash before adapter execution.

Example confirmation challenge:

```json
{
  "ok": false,
  "service": "graph",
  "application": "calendar",
  "operation": "calendar.create_event",
  "api_family": "microsoft_graph",
  "risk_level": "write_high",
  "data": {},
  "requires_confirmation": true,
  "confirmation": {
    "confirmation_id": "confirmation_mock_calendar_create_001",
    "status": "pending",
    "payload_hash": "hash_mock_calendar_create_001",
    "expires_at": "2026-07-01T15:10:00Z",
    "approved_at": null,
    "consumed_at": null,
    "message": "Approve this calendar event creation before resubmitting the invoke request."
  },
  "audit_id": "audit_mock_calendar_create_001",
  "warnings": [],
  "error": {
    "code": "CONFIRMATION_REQUIRED",
    "message": "Microsoft confirmation is required before executing this operation.",
    "details": {}
  },
  "metadata": {
    "mock": true
  }
}
```

Never recalculate, alter, or guess the hash in component code. Use the values returned by the connector.

## Audit policy

- Create audit records for connection lifecycle events, invoke attempts, confirmation creation, approval, consumption, and failures.
- Audit records may contain operation names, routing metadata, risk level, required scopes, sanitized context, request hashes, status, response status, warning counts, and sanitized data/error summaries.
- Audit records must not contain token material, connector keys, OAuth codes, client credentials, or unsanitized message/file/event contents.
- A started adapter dispatch and its terminal response should share the same `audit_id` whenever the service reaches execution.
- Confirmation challenges should have an audit entry even when the adapter is not executed.
- Confirmation challenge audit entries use `status=confirmation_required`; the later confirmed execution produces a separate `success` or `failed` audit event.

## Security rules

- Application components must not call Microsoft APIs directly.
- Application components must not implement OAuth, token refresh, token storage, or token encryption.
- Application components must not accept arbitrary URLs, hosts, paths, or headers for Microsoft API routing.
- All Microsoft tool calls must go through `MicrosoftConnectorClient` or `MockMicrosoftConnectorClient` in tests.
- Store only durable, non-secret identifiers such as `connection_id` in component inputs.
- Keep connector internal API keys on the backend/server side only. Never expose them to the frontend or save them in flow JSON.
- Validate required scopes against the registry before execution.
- Keep destructive operations behind confirmation and deployment policy.
- Treat operations that create local Langflow/JAI side effects as writes even when Microsoft Graph is read-only. For example, `onedrive.index_folder_for_rag` uses `Files.Read.All` because it only reads OneDrive content, but it is `write_low` because it creates a local RAG indexing job or persisted index metadata. It does not require confirmation by default, and every execution must be audited.

## Four resources, not one API

The connector talks to four separate OAuth *resources*, and Entra binds an access token to
exactly one of them. A token minted for Microsoft Graph is rejected with 401 by
`api.powerbi.com` no matter which scopes it carries, so the audience is selected per
operation from its registered `api_family` (see `_shared/resources.py`):

| `api_family` | Resource / token audience |
| --- | --- |
| `microsoft_graph` | no explicit scope — the connection's own resource |
| `powerbi_rest` | `https://analysis.windows.net/powerbi/api/.default` |
| `fabric_rest` | `https://api.fabric.microsoft.com/.default` |
| `dataverse_web_api` | `https://<your-org>.crm.dynamics.com/.default` |

Two consequences worth knowing before adding an operation:

- **Scope names are not globally unique.** Power BI and Fabric both publish
  `Workspace.Read.All`, and they mean different things. Consent requests are therefore
  resource-qualified (`https://analysis.windows.net/powerbi/api/Workspace.Read.All`), while
  the registry's `required_scopes` stay short and are matched with the prefix stripped —
  Entra echoes both forms back depending on the resource.
- **One connection covers one resource.** Entra will not grant an authorization spanning
  Outlook *and* Power BI; the request fails at the login page with an unhelpful
  invalid-scope error. `/api/v1/microsoft/connections` refuses a mixed-resource request up
  front instead, and each service is connected as its own connection.

Dataverse and Dynamics 365 additionally need the environment origin, which is both the API
host and the token audience. It is deployment configuration rather than a per-call
argument, because a payload that could choose it could point the user's credentials at any
host:

```bash
LANGFLOW_MICROSOFT_DATAVERSE_ENVIRONMENT_URL=https://contoso.crm.dynamics.com
```

Connection metadata may override it per connection for tenants running more than one
environment. Without it, Dataverse and Dynamics operations fail with `INVALID_INPUT`
naming the setting.

## Mock mode usage

Mock mode is for local component development, examples, and deterministic tests that must not contact Microsoft.

```bash
LANGFLOW_MICROSOFT_CONNECTOR_ENABLED=true
LANGFLOW_MICROSOFT_CONNECTOR_MODE=mock
LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY=fake-local-ms-connector-key
LANGFLOW_MICROSOFT_OAUTH_STATE_SECRET=fake-local-oauth-state-secret
```

Mock mode still exercises operation names, routing metadata, required scopes, risk levels, confirmation requirements, audit shape, and normalized `ok/data` response envelopes. Use fake `connection_id`, user, tenant, workspace, flow, confirmation, and audit identifiers.

## MicrosoftConnectorClient usage

Application components should use a backend-provided `MicrosoftConnectorClient` configured by the connector platform. The connector's internal service key is backend-only deployment configuration, supplied with `LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY`; it must not be exposed to builders, frontend code, flow JSON, component inputs, examples, or fixtures.

```python
response = await client.invoke(
    operation="outlook.search_emails",
    application="outlook_mail",
    service="graph",
    api_family="microsoft_graph",
    risk_level="read",
    required_scopes=["Mail.Read"],
    params={"folder_id": "inbox", "top": 10},
    body={"query": "contains(subject,'Quarterly planning')"},
)
messages = response.data["messages"]
```

For tests, use `MockMicrosoftConnectorClient` through backend-owned fixtures or helpers so test examples exercise the same `raw_invoke(...)` envelope-returning behavior and `invoke(...)` exception behavior without documenting internal key plumbing.

## Adding a new application component

1. Create or use the owned folder `src/lfx/src/lfx/components/microsoft/<application>/`.
2. Keep the component's public class name, `name`, input names, output names, and input types stable once shipped.
3. Expose exactly one user-facing job per component. Split broad tools before adding many unrelated inputs.
4. Add component metadata: `display_name`, `description`, `icon`, and category.
5. Use a durable `connection_id` input. Do not add token, OAuth, connector-key, or raw credential inputs.
6. Call only `MicrosoftConnectorClient` for execution.
7. Use registered application-level operation names.
8. Return normalized `data` to the canvas or agent tool caller.
9. Add tests in the mirrored application test folder.

## Adding a new operation

1. Add an `OperationSpec` in `connector_service/registry/operations.py` with an application-level operation name such as `<application>.<verb_object>`.
2. Set `application`, `display_name`, `service`, `api_family`, `risk_level`, `phase`, `required_scopes`, `request_fields`, `response_fields`, and `supports_mock`. Use `write_low` for local side effects such as `onedrive.index_folder_for_rag` creating RAG indexing jobs or index metadata, even when the Microsoft permission remains read-only.
3. Set `requires_confirmation=True` for high-risk or destructive operations. Low-risk writes such as `onedrive.index_folder_for_rag` do not require confirmation by default, but they must still create audit records.
4. Add validation for operation-specific fields.
5. Add mock adapter support for deterministic tests.
6. Add live adapter routing using fixed service base URLs and explicit field mapping.
7. Add or update application tool schema tests.
8. Add mock client tests, confirmation-required tests, missing-permission tests, and normalized-response tests.
9. Update sanitized docs and examples with `params`/`body` request fields and `ok`/`data` response fields.

## Test commands

```bash
uv run pytest src/backend/tests/unit/components/microsoft/test_examples_parse.py
uv run pytest src/backend/tests/unit/components/microsoft/test_docs_no_legacy_contract.py
uv run ruff check src/backend/tests/unit/components/microsoft/test_docs_no_legacy_contract.py
```

## Stage 8 connection-slot model

The Microsoft connector now treats a saved flow connection as a non-secret connection object rather than a raw credential. Flow JSON should store only a `connection_slot` alias such as `default`, allowed non-secret metadata, and component inputs. The backend resolves that slot per current Langflow user and flow through `/api/v1/microsoft/connection-slots/{connection_slot}`.

Connection slot behavior:

- `default` is the default slot for Microsoft components unless the builder selects another snake-case alias.
- Shared flows are per-user: when Alice and Bob open the same shared flow, the same slot name resolves to each user's own Microsoft connection.
- Re-consent creates a replacement connection for the same slot when extra scopes or applications are needed. The old slot binding is replaced; flow JSON does not change and never receives token material.
- The public object returned for a slot includes connection status, granted scopes, authorized applications, and expiry metadata only.

PowerPoint is part of the Microsoft bundle under `src/lfx/src/lfx/components/microsoft/powerpoint/`. Its first release uses OneDrive personal drive files as the primary source, supports `.pptx` and `.ppt`, creates a new file by default, and supports read-only text extraction plus text, image, and table slide updates. Template placeholders use `{{placeholder_name}}` and placeholder names must match `^[a-z0-9_]+$`.

Frontend Microsoft icons must be self-drawn, non-official, Microsoft-inspired Fluent 2 / 3D-style assets. Do not copy official Microsoft product SVG or icon files unless explicit compatible licensing is recorded in the repository.
