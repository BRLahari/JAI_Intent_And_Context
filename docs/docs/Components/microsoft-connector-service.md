# Microsoft Connector Service

The Microsoft Connector Service is the backend-owned contract boundary for Langflow Microsoft application components. It owns OAuth, token handling, operation routing, confirmations, audit, mock/live adapter selection, and normalized request/response envelopes.

## Frontend Microsoft Bundle

- Frontend Bundles now include a Microsoft collection.
- Microsoft is the only UI entry point for all Microsoft application components.
- Future Outlook, Calendar, SharePoint, Teams, Excel, To Do, OneDrive, Planner, OneNote, Bookings, Power BI, Fabric, Dataverse, and Dynamics components must appear under the Microsoft bundle.
- Do not create new top-level frontend bundles for Outlook, OneDrive, Power BI, Fabric, Dataverse, or other Microsoft apps.
- Application component code must live under `src/lfx/src/lfx/components/microsoft/<application>/`.
- The current `MicrosoftConnectorServiceInfo` placeholder only makes the bundle visible and exposes development rules. It returns static bundle metadata only; it does not accept secrets, OAuth codes, tokens, or connector API keys, and it does not call Microsoft or connector service endpoints.
- Its placeholder rule metadata must stay aligned with these canonical rules: application components must live under `src/lfx/src/lfx/components/microsoft/<application>/`, must use `MicrosoftConnectorClient`, and must not handle OAuth, tokens, or direct Microsoft API calls.
- Real application components still need to be implemented later by their owning teams inside their application folders.

## Contract facts

- **Route base:** `/api/v1/microsoft`
- **Development branch:** `ms-connector`
- **Application folder ownership:** application component code belongs in `src/lfx/src/lfx/components/microsoft/<application>/`.
- **Test mirror:** application tests should mirror the application folder under `src/lfx/tests/unit/components/microsoft/<application>/` when they do not need backend fixtures.
- **Operation registry:** operation names are application-level public contracts.
- **Routing metadata:** `service` and `api_family` route requests to Graph, Power BI, SharePoint, Teams, or other service adapters. They are not operation names.

## Route map

| Area | Route | Audience | Purpose |
|---|---|---|---|
| Operations | `GET /api/v1/microsoft/operations` | Backend/component tooling | List registered operations and metadata. |
| Connections | `POST /api/v1/microsoft/connections` | Current Langflow user | Start a Microsoft connection. |
| Connections | `GET /api/v1/microsoft/connections/{connection_id}` | Current Langflow user | Read sanitized connection state. |
| Connections | `DELETE /api/v1/microsoft/connections/{connection_id}` | Current Langflow user | Revoke a connection. |
| OAuth | `GET /api/v1/microsoft/oauth/callback` | Microsoft redirect | Validate state and complete live OAuth. |
| Invoke | `POST /api/v1/microsoft/invoke` | Internal connector client | Invoke a registered operation. |
| Confirmations | `POST /api/v1/microsoft/confirmations` | Current Langflow user | Approve an exact high-risk operation. |
| Audit | `GET /api/v1/microsoft/audit` | Authorized backend/user tooling | Read sanitized audit events. |

Internal calls use `X-Langflow-Microsoft-Connector-Key` and user-scoped internal routes also include `X-Langflow-Microsoft-User-Id`. These headers stay server side.

## Standard request envelope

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

Use `params` for query-style controls and `body` for operation input documents. Do not use a top-level `payload` field in new invokes.

## Standard response envelope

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

Business data is always under `data`. New examples must not document root `success` or root `result` response fields.

## Client invoke semantics

`MicrosoftConnectorClient` and `MockMicrosoftConnectorClient` expose the same invoke behavior:

- `raw_invoke(...)` returns the standard `ok`/`data` envelope exactly as the connector service contract defines it. It does not raise business exceptions for `ok=false` responses such as confirmation challenges or input validation failures.
- `invoke(...)` calls `raw_invoke(...)` and returns the `MicrosoftInvokeResponse` only when `ok=true`. When the envelope has `ok=false`, it raises `ConnectorConfirmationRequired` for confirmation challenges (`requires_confirmation=true` or `error.code="CONFIRMATION_REQUIRED"`) and raises `ConnectorOperationError` for other operation failures.
- In tests, prefer `raw_invoke(...)` when asserting the response envelope (`ok`, `data`, `error`, `requires_confirmation`, `confirmation`) and prefer `invoke(...)` when asserting component exception handling.

## Confirmation handshake

High-risk operations return a challenge before adapter execution.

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

Handshake rules:

1. Invoke with final `params` and `body`.
2. Ask the user to approve the exact operation described by the connector.
3. Retry the same operation with unchanged `params` and `body` plus the returned confirmation identifiers.
4. Let the service verify the hash, TTL, single-use state, connection ownership, scopes, and operation match.

## Audit policy

- Audit connection lifecycle, invoke attempts, confirmation creation/approval/consumption, adapter success, and controlled failures.
- Store operation metadata, actor identifiers, sanitized context, status, hashes, warnings, and sanitized summaries.
- Do not store token material, connector keys, OAuth codes, client credentials, or unsanitized Microsoft content.
- Return `audit_id` in the standard response envelope whenever an audit entry exists.

## Security rules

- Application components must not call Microsoft APIs directly.
- Application components must not process OAuth callback codes, access tokens, refresh tokens, token refresh, token storage, or token encryption.
- All tools call `MicrosoftConnectorClient`; tests may use `MockMicrosoftConnectorClient`.
- Components store and pass only `connection_id` plus non-secret operation inputs.
- Live adapters use fixed Microsoft service base URLs and explicit operation mappings.
- Destructive and high-risk writes require confirmation and deployment policy approval.
- Operations that create Langflow/JAI-local side effects are writes even if they only read Microsoft data. `onedrive.index_folder_for_rag` keeps the read-only `Files.Read.All` Microsoft scope because it reads OneDrive files, but it is `write_low` because it creates a local RAG indexing job or persisted index metadata. It does not require confirmation by default, and the invoke must be audited.

## Mock mode usage

Use mock mode for local development, docs, fixtures, and deterministic tests.

```bash
LANGFLOW_MICROSOFT_CONNECTOR_ENABLED=true
LANGFLOW_MICROSOFT_CONNECTOR_MODE=mock
LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY=fake-local-ms-connector-key
LANGFLOW_MICROSOFT_OAUTH_STATE_SECRET=fake-local-oauth-state-secret
```

Mock mode validates the same registry metadata and normalized envelopes as live mode without contacting Microsoft.

## MicrosoftConnectorClient usage

```python
from lfx.components.microsoft.connector_client import build_connector_client

client = build_connector_client(
    connector_base_url="http://localhost:7860/api/v1/microsoft",
    connection={"connection_id": "mconn_mock_outlook_read_001"},
    connection_slot="default",
    user_id="user_mock_001",
    timeout_seconds=30.0,
    default_context={
        "workspace_id": "workspace_mock_001",
        "flow_id": "flow_mock_outlook_search",
        "component_id": "component_mock_outlook_search",
        "tool": "outlook_mail_search",
        "mock": True,
    },
)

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

## Adding a new application component

1. Add component code under `src/lfx/src/lfx/components/microsoft/<application>/`.
2. Add tests under the mirrored application test folder.
3. Use only registered application-level operation names.
4. Route execution through `MicrosoftConnectorClient`.
5. Keep OAuth and token handling out of the component.
6. Return normalized `data` to the caller.

## Adding a new operation

1. Register the operation in `connector_service/registry/operations.py` with an application-level name.
2. Define `application`, `service`, `api_family`, `risk_level`, `required_scopes`, request fields, and response fields. Use `write_low` when an operation creates local connector side effects such as RAG indexing metadata without writing back to Microsoft files.
3. Add confirmation policy for high-risk or destructive writes. Low-risk writes such as `onedrive.index_folder_for_rag` do not require confirmation by default, but they must be audited.
4. Add operation-specific validation, mock adapter support, and live adapter routing.
5. Add operation-specific tool schema tests, mock client tests, confirmation-required tests, missing-permission tests, and normalized-response tests.
6. Update sanitized docs/examples with `params`/`body` and `ok`/`data` envelopes.

## Test commands

```bash
uv run pytest src/backend/tests/unit/components/microsoft/test_examples_parse.py
uv run pytest src/backend/tests/unit/components/microsoft/test_docs_no_legacy_contract.py
uv run ruff check src/backend/tests/unit/components/microsoft/test_docs_no_legacy_contract.py
```

## Connection slots and per-user shared flows

The route base remains `/api/v1/microsoft`. The focused Microsoft operation registry currently exposes 96 public operations, including PowerPoint Phase 3 operations.

Connection slots decouple saved flow JSON from per-user OAuth state:

| Area | Route | Purpose |
|---|---|---|
| Connection slots | `POST /api/v1/microsoft/connection-slots/{connection_slot}/authorize` | Start consent for a flow slot such as `default`. |
| Connection slots | `GET /api/v1/microsoft/connection-slots/{connection_slot}?flow_id=...` | Resolve the current user's sanitized connection object for a flow slot. |
| Connection slots | `POST /api/v1/microsoft/connection-slots/{connection_slot}/reconsent` | Replace the slot binding after consent for missing scopes or applications. |
| Connection slots | `DELETE /api/v1/microsoft/connection-slots/{connection_slot}?flow_id=...` | Revoke the current user's slot binding. |

A shared flow stores only the slot alias and non-secret metadata. Each user authorizes the same slot independently, so the slot resolves to that user's connection at runtime. Re-consent replaces the active slot binding without requiring a flow JSON edit.

## PowerPoint Phase 3

PowerPoint is registered as application `powerpoint` in the Microsoft bundle. The first PowerPoint phase uses OneDrive personal drive files, supports `.pptx` and `.ppt`, and covers search, metadata, download, read-only text extraction, create from template, add slide, update slide, upload, replace, and destructive delete. Destructive operations remain blocked by default and must use confirmation when policy allows them.

For upload and replace operations, prefer `content_ref` drive item mappings, for example `{"content_ref": {"drive_id": "drive-1", "item_id": "template-1"}, "file_name": "deck.pptx"}`. Inline `content` is advanced and reserved for small mock/test payloads only; do not store PowerPoint file bytes or large base64 strings in flow JSON.
