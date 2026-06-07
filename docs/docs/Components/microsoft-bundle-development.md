---
title: Microsoft bundle development
description: Developer guide for adding Microsoft application components as Langflow Tools with registered connector operations, confirmation handling, mock tests, and security boundaries.
slug: /microsoft-bundle-development
---

The Microsoft bundle adds canvas components for Microsoft applications such as Outlook, OneDrive, Teams, Power BI,
Fabric, Excel, SharePoint, Planner, and To Do. Each application component must stay a thin Langflow Tool wrapper around
a registered Microsoft connector operation. The connector service owns Microsoft OAuth, token handling, policy,
confirmation, audit, and adapter dispatch.

Use this guide when you add or update a Microsoft application component in `src/lfx/src/lfx/components/microsoft/`.
For the backend connector architecture and route contract, see [Microsoft Connector Service](./microsoft-connector-service.md).

:::warning Components are flow contracts
Saved flows reference component class names, component `name` values, input names, output names, and tool/operation
semantics. Treat those values as stable once shipped. To replace behavior that would break saved flows, add a new
component or operation and mark the old component as legacy instead of renaming or removing it.
:::

:::info Safe examples only
Examples on this page use fake connection IDs, fake user IDs, and deterministic mock data. Do not put access tokens,
refresh tokens, authorization codes, client secrets, encrypted token values, connector API keys, tenant secrets, or
bearer headers in components, docs, saved flows, logs, fixtures, or tests.
:::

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

## Add a Langflow Tool from a Microsoft application component

Every Microsoft application component should expose a Langflow Tool by mapping user-visible component inputs to one
registered connector operation:

1. Keep the component class name and `name` attribute stable after release.
2. Keep input names, input types, output names, and output types backwards-compatible.
3. Add new optional inputs instead of changing or removing existing inputs.
4. Preserve Tool Mode behavior: the tool should accept the same visible fields a user can configure on the canvas and
   return a JSON-serializable result that an Agent can inspect.
5. Keep the connector operation name stable. The operation string is part of the component's runtime contract, not an
   implementation detail.
6. Use visible inputs for flow-specific values such as `connection_id`, message IDs, file IDs, query filters, or send
   bodies. Do not rely on hidden globals or side-channel state.

A component should collect only the values needed for a single job, build an invoke context, invoke the connector
client, and normalize the response for the tool output.

```python
from lfx.components.microsoft.connector_client import (
    MicrosoftConnectorClient,
    build_context,
    normalize_tool_response,
)

OPERATION = "graph.drive.files.list"


async def list_drive_files(
    *,
    connector_base_url: str,
    connector_api_key: str,
    connection_id: str,
    user_id: str,
    folder_id: str | None = None,
    top: int = 25,
) -> dict:
    client = MicrosoftConnectorClient(
        connector_base_url=connector_base_url,
        connector_api_key=connector_api_key,
        connection_id=connection_id,
        user_id=user_id,
        default_context=build_context(
            component_name="MicrosoftOneDriveFiles",
            tool_name="list_drive_files",
        ),
    )

    response = await client.invoke(
        operation=OPERATION,
        params={"folder_id": folder_id, "top": top},
        context={"request_id": "example-request-id"},
    )
    return normalize_tool_response(response)
```

The normalized response is a plain dictionary with the connector envelope fields, including `operation`, `success`,
`audit_id`, `result`, `error`, `confirmation`, and `metadata`. Tool callers should read business data from `result`.

## Choose and reference a registered operation

Registered operation names, risk levels, scopes, request fields, response fields, mock support, and confirmation
requirements are defined in
`src/lfx/src/lfx/components/microsoft/connector_service/registry/operations.py`.
Choose from that registry before adding component code.

When selecting an operation:

- Pick the exact operation for the component's single job. For example, list files with `graph.drive.files.list`; do
  not make a generic component that switches among unrelated mail, drive, and calendar operations.
- Match component inputs to the operation's `request_fields`. If a field is not in the registry, add it to the
  registry and adapter contract before using it from a component.
- Match component output parsing to the operation's `response_fields`. Do not invent response fields in component code.
- Preserve the operation string after release. If semantics need to change incompatibly, register a new operation name
  and migrate new components to it.
- Respect `requires_confirmation=True`. High-risk or destructive operations must support the connector confirmation
  flow instead of bypassing it.

For example, a send-mail component should reference the registered `graph.mail.send` operation because that entry owns
its application label, Microsoft service/API family, risk level, required scopes, request fields, response fields, and
confirmation requirement.

## Use `MicrosoftConnectorClient`

Import the connector client from `lfx.components.microsoft.connector_client`.

```python
from lfx.components.microsoft.connector_client import MicrosoftConnectorClient, normalize_tool_response

client = MicrosoftConnectorClient(
    connector_base_url="http://langflow.example.invalid/api/v1/microsoft",
    connector_api_key="fake-internal-key-for-example-only",
    connection_id="conn_example_123",
    user_id="user_example_456",
)

response = await client.invoke(
    operation="graph.mail.messages.list",
    params={"folder_id": "inbox", "top": 10},
    body={},
    context={
        "component_id": "MicrosoftOutlookMail",
        "tool": "list_messages",
        "flow_id": "flow_example_789",
        "session_id": "session_example_abc",
        "request_id": "request_example_def",
    },
)

payload = normalize_tool_response(response)
messages = payload["result"]["messages"]
```

`connection_id` selects the user's saved Microsoft connection. The component should pass operation arguments through
`params` and `body`; the client merges them into the connector invoke payload. Use `context` for sanitized execution
metadata only, such as component ID, tool name, flow ID, session ID, request ID, user ID, or tenant ID. Never put token
material or secrets in `params`, `body`, or `context`.

## Handle `ConnectorConfirmationRequired`

Operations with `requires_confirmation=True` return a confirmation challenge until the user approves the exact payload
hash. Application components must surface that approval requirement to the UI or agent caller and retry only with the
confirmation data returned by the connector.

```python
from lfx.components.microsoft.connector_client import ConnectorConfirmationRequired, MicrosoftConnectorClient

client = MicrosoftConnectorClient(
    connector_base_url="http://langflow.example.invalid/api/v1/microsoft",
    connector_api_key="fake-internal-key-for-example-only",
    connection_id="conn_example_123",
    user_id="user_example_456",
)

operation = "graph.mail.send"
payload = {
    "to": ["recipient@example.invalid"],
    "subject": "Quarterly update",
    "body": "Mock body for documentation.",
}

try:
    first_response = await client.invoke(operation=operation, body=payload)
except ConnectorConfirmationRequired as exc:
    confirmation = exc.confirmation
    if confirmation is None:
        raise

    # User approval step: render confirmation.message and a sanitized preview in the UI.
    # The approval call records that the user approved this exact confirmation.
    approved = await client.approve_confirmation(confirmation.confirmation_id)

    # Confirmed retry: submit both values returned by the connector confirmation contract.
    confirmed_response = await client.invoke(
        operation=operation,
        body=payload,
        confirmation_id=approved.confirmation_id,
        payload_hash=approved.payload_hash,
    )
```

Do not recalculate, alter, or guess the payload hash in component code. Use the `confirmation_id` and `payload_hash`
returned by the connector. The retry payload must match the payload that was approved; changing recipients, message
body, file IDs, event IDs, or other operation inputs requires a new confirmation.

## Write mock client tests

Use `MockMicrosoftConnectorClient` from
`src/lfx/src/lfx/components/microsoft/connector_client/mock_client.py`
for component tests. The mock is async, deterministic, registry-backed, and token-blind. It exercises the same operation
names, request fields, response fields, and confirmation requirements as connector mock mode without network I/O.

### Test a read operation success

```python
import pytest

from lfx.components.microsoft.connector_client import MockMicrosoftConnectorClient, normalize_tool_response


@pytest.mark.asyncio
async def test_drive_files_list_success():
    client = MockMicrosoftConnectorClient(
        connector_base_url="http://mock.invalid/api/v1/microsoft",
        connector_api_key="fake-test-key",
        connection_id="conn_test_123",
        user_id="user_test_456",
    )

    response = await client.invoke(
        operation="graph.drive.files.list",
        params={"folder_id": "root", "top": 1},
        context={"component_id": "MicrosoftOneDriveFiles", "tool": "list_drive_files"},
    )
    payload = normalize_tool_response(response)

    assert payload["success"] is True
    assert payload["operation"] == "graph.drive.files.list"
    assert payload["result"]["files"][0]["id"].startswith("mock-file-")
```

### Test high-risk confirmation required

The mock returns a confirmation-required envelope for operations that require approval. Use
`require_confirmation_response` if the component helper expects the same exception shape as the HTTP client.

```python
import pytest

from lfx.components.microsoft.connector_client import (
    ConnectorConfirmationRequired,
    MockMicrosoftConnectorClient,
    require_confirmation_response,
)


@pytest.mark.asyncio
async def test_send_mail_requires_confirmation():
    client = MockMicrosoftConnectorClient(
        connector_base_url="http://mock.invalid/api/v1/microsoft",
        connector_api_key="fake-test-key",
        connection_id="conn_test_123",
        user_id="user_test_456",
    )

    response = await client.invoke(
        operation="graph.mail.send",
        body={
            "to": ["recipient@example.invalid"],
            "subject": "Mock subject",
            "body": "Mock body",
        },
    )

    with pytest.raises(ConnectorConfirmationRequired) as raised:
        require_confirmation_response(response)

    confirmation = raised.value.confirmation
    assert confirmation is not None
    assert confirmation.confirmation_id.startswith("mock-confirmation-")
```

### Test an approved confirmation retry

```python
import pytest

from lfx.components.microsoft.connector_client import (
    ConnectorConfirmationRequired,
    MockMicrosoftConnectorClient,
    require_confirmation_response,
)


@pytest.mark.asyncio
async def test_send_mail_approved_confirmation_retry():
    client = MockMicrosoftConnectorClient(
        connector_base_url="http://mock.invalid/api/v1/microsoft",
        connector_api_key="fake-test-key",
        connection_id="conn_test_123",
        user_id="user_test_456",
    )
    body = {
        "to": ["recipient@example.invalid"],
        "subject": "Mock subject",
        "body": "Mock body",
    }

    first_response = await client.invoke(operation="graph.mail.send", body=body)
    with pytest.raises(ConnectorConfirmationRequired) as raised:
        require_confirmation_response(first_response)
    confirmation = raised.value.confirmation
    assert confirmation is not None

    approved = await client.approve_confirmation(confirmation.confirmation_id)
    retry_response = await client.invoke(
        operation="graph.mail.send",
        body=body,
        confirmation_id=approved.confirmation_id,
        payload_hash=approved.payload_hash,
    )

    assert retry_response.success is True
    assert retry_response.result["message_id"].startswith("mock-message-")
```

### Assert token material never appears in mock responses

Add a regression assertion that serializes the response and checks that secret-looking inputs are absent. The mock
adapter ignores token material and must not echo connector API keys, access tokens, refresh tokens, or authorization
headers.

```python
import json

import pytest

from lfx.components.microsoft.connector_client import MockMicrosoftConnectorClient, normalize_tool_response


@pytest.mark.asyncio
async def test_mock_response_does_not_expose_tokens():
    client = MockMicrosoftConnectorClient(
        connector_base_url="http://mock.invalid/api/v1/microsoft",
        connector_api_key="fake-test-key",
        connection_id="conn_test_123",
        user_id="user_test_456",
    )

    response = await client.invoke(operation="graph.me.get")
    serialized = json.dumps(normalize_tool_response(response), sort_keys=True)

    forbidden = [
        "fake-test-key",
        "access_token",
        "refresh_token",
        "authorization",
        "Bearer ",
    ]
    assert all(value not in serialized for value in forbidden)
```

## Security rules for Microsoft application components

Application components must stay token-blind. They must not implement or duplicate connector-service responsibilities.

Microsoft application components **must not**:

- Implement OAuth authorization or OAuth callback handling.
- Store refresh tokens, access tokens, authorization codes, encrypted token values, client secrets, connector API keys,
  or bearer headers.
- Refresh Microsoft tokens.
- Encrypt or decrypt token material.
- Call Microsoft Graph, Power BI, Fabric, SharePoint, Excel, Planner, To Do, or other Microsoft APIs directly.
- Accept arbitrary Microsoft URLs from users and send connector-owned credentials to them.
- Write token material or private connector headers to logs, traces, audit context, saved flows, mock responses, or test
  snapshots.

Microsoft application components **should only**:

- Accept and pass `connection_id` for the user's Microsoft connection.
- Invoke registered operation names through `MicrosoftConnectorClient` or `MockMicrosoftConnectorClient` in tests.
- Pass operation inputs as sanitized `params` and `body` data.
- Pass sanitized component/tool metadata in `context`.
- Return normalized connector responses that preserve `audit_id` and hide token details.

