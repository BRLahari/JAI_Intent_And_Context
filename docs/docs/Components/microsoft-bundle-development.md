# Microsoft Bundle Development Guide

This guide is for teams adding Microsoft application components and tools to Langflow. The connector service is already the contract boundary; application bundles should stay small, canvas-first, and registry-driven.

## Frontend Microsoft Bundle

- Frontend Bundles now include a Microsoft collection.
- Microsoft is the only UI entry point for all Microsoft application components.
- Future Outlook, Calendar, SharePoint, Teams, Excel, To Do, OneDrive, Planner, OneNote, Bookings, Power BI, Fabric, Dataverse, and Dynamics components must appear under the Microsoft bundle.
- Do not create new top-level frontend bundles for Outlook, OneDrive, Power BI, Fabric, Dataverse, or other Microsoft apps.
- Application component code must live under `src/lfx/src/lfx/components/microsoft/<application>/`.
- The current `MicrosoftConnectorServiceInfo` placeholder only makes the bundle visible and exposes development rules. It returns static bundle metadata only; it does not accept secrets, OAuth codes, tokens, or connector API keys, and it does not call Microsoft or connector service endpoints.
- Its placeholder rule metadata must stay aligned with these canonical rules: application components must live under `src/lfx/src/lfx/components/microsoft/<application>/`, must use `MicrosoftConnectorClient`, and must not handle OAuth, tokens, or direct Microsoft API calls.
- Real application components still need to be implemented later by their owning teams inside their application folders.

## Required ownership model

- Each application component codebase must live in `src/lfx/src/lfx/components/microsoft/<application>/`.
- Each application component test mirror should live in `src/lfx/tests/unit/components/microsoft/<application>/` when it can run in `lfx` without backend fixtures.
- Backend-dependent tests may live under `src/backend/tests/unit/components/microsoft/`, but should still mirror application names in file names or subfolders.
- The connector service owns OAuth, token handling, route definitions, confirmations, audit, registry metadata, and live/mock adapter dispatch.

Example layout:

```text
src/lfx/src/lfx/components/microsoft/outlook_mail/
├── __init__.py
├── search_emails.py
└── tools.py

src/lfx/tests/unit/components/microsoft/outlook_mail/
├── test_search_emails_schema.py
├── test_search_emails_mock_client.py
└── test_search_emails_permissions.py
```

## Non-negotiable rules

- Application components must not call Microsoft APIs directly.
- Application components must not process OAuth, callback codes, access tokens, refresh tokens, token refresh, token storage, or token encryption.
- All tools call `MicrosoftConnectorClient`; tests may use `MockMicrosoftConnectorClient`.
- Components use application-level operation names from the registry, such as `outlook.search_emails`, `calendar.create_event`, or `powerbi.refresh_dataset`.
- `service` and `api_family` are routing metadata only. They are not operation names.
- Put query-style inputs in `params` and document-style inputs in `body`.
- Read response business data from `data`.

## Operation registry contract

The source of truth is `src/lfx/src/lfx/components/microsoft/connector_service/registry/operations.py`. Every component must map to a registered operation and copy the registry metadata into tests.

An operation spec defines:

- `operation`: stable application-level operation name.
- `application`: owning application folder and UI/tool domain.
- `service`: connector service route family, for example Graph or Power BI.
- `api_family`: concrete adapter family.
- `risk_level`: read, low-risk write, high-risk write, or destructive. Use `write_low` for operations that create Langflow/JAI-local side effects, such as `onedrive.index_folder_for_rag` creating a RAG indexing job or persisted index metadata, even when Microsoft Graph access is read-only.
- `required_scopes`: permission set required before execution. Keep `onedrive.index_folder_for_rag` on `Files.Read.All` unless indexing writes back to Microsoft files.
- `request_fields`: operation-specific fields accepted in `params` or `body`.
- `response_fields`: fields expected under the normalized `data` object.
- `requires_confirmation`: whether the first invoke must return a confirmation challenge.

## Standard client usage

Use the actual constructor signature for both live client and mock client:

```python
from lfx.components.microsoft.connector_client import MicrosoftConnectorClient

client = MicrosoftConnectorClient(
    connector_base_url="http://localhost:7860/api/v1/microsoft",
    connector_api_key="fake-server-side-connector-key",
    connection_id="mconn_mock_outlook_read_001",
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

## Confirmation-required operations

High-risk operations return a normalized challenge before execution. Component code must not guess or recalculate the hash.

```python
from lfx.components.microsoft.connector_client import ConnectorConfirmationRequired

try:
    await client.invoke(
        operation="calendar.create_event",
        application="calendar",
        service="graph",
        api_family="microsoft_graph",
        risk_level="write_high",
        required_scopes=["Calendars.ReadWrite"],
        body={
            "calendar_id": "primary",
            "subject": "Mock project kickoff",
            "start": {"dateTime": "2026-07-01T15:00:00", "timeZone": "UTC"},
            "end": {"dateTime": "2026-07-01T16:00:00", "timeZone": "UTC"},
        },
    )
except ConnectorConfirmationRequired as challenge:
    confirmation = challenge.confirmation
    approved = await wait_for_user_approval(confirmation.confirmation_id)
    response = await client.invoke(
        operation="calendar.create_event",
        application="calendar",
        service="graph",
        api_family="microsoft_graph",
        risk_level="write_high",
        required_scopes=["Calendars.ReadWrite"],
        body={
            "calendar_id": "primary",
            "subject": "Mock project kickoff",
            "start": {"dateTime": "2026-07-01T15:00:00", "timeZone": "UTC"},
            "end": {"dateTime": "2026-07-01T16:00:00", "timeZone": "UTC"},
        },
        confirmation={
            "confirmation_id": approved.confirmation_id,
            "payload_hash": approved.payload_hash,
        },
    )
```

The retry must keep the same operation, `params`, and `body` that the user approved.

## Required PR test coverage

Every application component PR must add:

- Operation-specific tool schema tests.
- Mock client tests.
- Confirmation required tests for high-risk and destructive operations.
- Missing permission tests.
- Normalized response tests that assert business data is read from `data`.

Recommended test names:

```text
test_<application>_<operation>_tool_schema_matches_registry
test_<application>_<operation>_mock_client_returns_normalized_data
test_<application>_<operation>_requires_confirmation_when_registered
test_<application>_<operation>_rejects_missing_permission
test_<application>_<operation>_normalizes_response_envelope
```

## Mock client test pattern

```python
import pytest

from lfx.components.microsoft.connector_client import MockMicrosoftConnectorClient


@pytest.mark.asyncio
async def test_outlook_search_emails_mock_client_returns_normalized_data():
    client = MockMicrosoftConnectorClient(
        connector_base_url="http://localhost:7860/api/v1/microsoft",
        connector_api_key="fake-server-side-connector-key",
        connection_id="mconn_mock_outlook_read_001",
        user_id="user_mock_001",
        default_context={"tool": "outlook_mail_search", "mock": True},
    )

    response = await client.invoke(
        operation="outlook.search_emails",
        application="outlook_mail",
        service="graph",
        api_family="microsoft_graph",
        risk_level="read",
        required_scopes=["Mail.Read"],
        params={"folder_id": "inbox", "top": 5},
        body={"query": "contains(subject,'Quarterly planning')"},
    )

    assert response.ok is True
    assert response.operation == "outlook.search_emails"
    assert response.data["messages"][0] == {
        "message_id": "mock-message-001",
        "subject": "Quarterly planning",
        "from": {
            "email": "sender@example.invalid",
            "name": "Mock Sender",
        },
        "received_at": "2026-07-01T14:00:00Z",
        "body_preview": "Quarterly planning summary...",
    }
    assert response.data["next_link"] is None
```

## Missing permission test pattern

```python
import pytest

from lfx.components.microsoft._shared.permissions import MissingMicrosoftScopeError, validate_required_scopes


def test_outlook_search_emails_rejects_missing_permission():
    with pytest.raises(MissingMicrosoftScopeError):
        validate_required_scopes(required_scopes=["Mail.Read"], granted_scopes=["User.Read"])
```

## Normalized response test pattern

```python
async def test_calendar_create_event_normalizes_response_envelope(mock_calendar_client):
    response = await mock_calendar_client.invoke(
        operation="calendar.create_event",
        application="calendar",
        service="graph",
        api_family="microsoft_graph",
        risk_level="write_high",
        required_scopes=["Calendars.ReadWrite"],
        body={
            "calendar_id": "primary",
            "subject": "Mock project kickoff",
            "start": {"dateTime": "2026-07-01T15:00:00", "timeZone": "UTC"},
            "end": {"dateTime": "2026-07-01T16:00:00", "timeZone": "UTC"},
        },
        confirmation={
            "confirmation_id": "confirmation_mock_calendar_create_001",
            "payload_hash": "hash_mock_calendar_create_001",
        },
    )

    assert response.ok is True
    assert response.application == "calendar"
    assert response.operation == "calendar.create_event"
    assert response.data["event"]["id"].startswith("mock-")
```

## Adding a new application component

1. Create the application folder if it does not exist.
2. Add a focused component or tool module for one user-visible job.
3. Add canvas metadata and stable inputs/outputs.
4. Accept `connection_id` and operation-specific non-secret inputs.
5. Call `MicrosoftConnectorClient.invoke` with registry metadata.
6. Return normalized `data` to the tool or component output.
7. Add the required tests and update docs/examples.

## Adding a new operation

1. Register the operation in the registry with an application-level name.
2. Define required scopes, risk level, request fields, response fields, and confirmation policy. Low-risk writes such as `onedrive.index_folder_for_rag` do not require confirmation by default, but they must be audited.
3. Add operation validation.
4. Add deterministic mock adapter support.
5. Add live adapter routing with fixed service base URLs.
6. Add application component/tool code under the application folder.
7. Add required test coverage and sanitized docs/examples.

## Commands

```bash
uv run pytest src/backend/tests/unit/components/microsoft/test_examples_parse.py
uv run pytest src/backend/tests/unit/components/microsoft/test_docs_no_legacy_contract.py
uv run ruff check src/backend/tests/unit/components/microsoft/test_docs_no_legacy_contract.py
```

## Connection object and slot rules

Microsoft application components should expose a non-secret connection object/slot input rather than a raw connection identifier. The default slot is `default`; custom slots must be stable aliases suitable for saved flow JSON. Components may store only the slot alias and non-secret connection metadata. They must never serialize credential material, OAuth callback data, connector service keys, or authorization header values.

Shared flows are resolved per current Langflow user. If additional scopes are missing, components should direct the user through slot re-consent instead of changing flow JSON. Re-consent replaces the backend slot binding and preserves the same slot alias.

## Current application folders

The Microsoft bundle includes Outlook Mail, Calendar, SharePoint, Teams, Excel, To Do, OneDrive, Planner, OneNote, Bookings, PowerPoint, Power BI, Fabric, Dataverse, and Dynamics. PowerPoint components live under `src/lfx/src/lfx/components/microsoft/powerpoint/` and use application value `powerpoint`.

## Icon policy

Frontend Microsoft icons must be self-drawn, non-official, Microsoft-inspired assets in the project's style. Do not copy official Microsoft product SVGs or icon files into `src/frontend/src/icons/` unless explicit compatible licensing is documented with the asset.
