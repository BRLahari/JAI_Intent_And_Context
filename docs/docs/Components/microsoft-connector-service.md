---
title: Microsoft Connector Service
slug: /microsoft-connector-service
---

The **Microsoft Connector Service** is the internal execution contract used by Microsoft connector components.
It invokes registered Microsoft operations by `connection_id`, records audit state, enforces OAuth scope and
risk policy, and sanitizes responses so token material never leaves the connector service boundary.

:::info
Examples on this page use fake connection IDs and fake API keys. Do not put real access tokens, refresh
tokens, encrypted token values, client secrets, or production internal API keys in docs, saved flows, logs, or
audit context.
:::

## Invoke endpoint

Internal callers invoke Microsoft operations with `POST /api/v1/microsoft/invoke`.

```http
POST /api/v1/microsoft/invoke
Content-Type: application/json
X-Langflow-Microsoft-Connector-Key: fake-ms-connector-api-key
```

The `X-Langflow-Microsoft-Connector-Key` value must match the deployment setting
`LANGFLOW_MICROSOFT_CONNECTOR_INTERNAL_API_KEY`. Treat this header as secret material and never expose it to
users or flow JSON.

## Operation registry discovery

Internal callers can discover registered Microsoft operations with `GET /api/v1/microsoft/operations` before
wiring connector components to the invoke endpoint. Component teams use this registry endpoint to verify stable
operation names, required permissions, and operation metadata before shipping or updating Microsoft connector
components.

```http
GET /api/v1/microsoft/operations?application=Outlook%20Mail&service=graph&api_family=microsoft_graph&risk_level=write_high&phase=phase_1
X-Langflow-Microsoft-Connector-Key: fake-ms-connector-api-key
```

The response is an object with an `operations` array:

```json
{
  "operations": [
    {
      "operation": "graph.mail.send",
      "application": "Outlook Mail",
      "service": "graph",
      "api_family": "microsoft_graph",
      "risk_level": "write_high",
      "phase": "phase_1",
      "required_scopes": ["Mail.Send"],
      "requires_confirmation": true,
      "supports_mock": true,
      "description": "Send an email message.",
      "request_fields": ["to", "subject", "body"],
      "response_fields": ["message_id"]
    }
  ]
}
```

Frontend and testing tools can read `required_scopes`, `risk_level`, `requires_confirmation`, `request_fields`,
and `response_fields` from each registry entry to build UI affordances, validate fixtures, and assert connector
contracts without invoking an operation. Supported query filters are `application`, `service`, `api_family`,
`risk_level`, and `phase`; phase values are stable rollout identifiers such as `phase_1`, `phase_2`, and `phase_3`.

Use only fake internal API key values in examples and tests, as shown above. Do not expose production connector
keys in frontend code, saved flows, logs, docs, or test fixtures.

## Read operation example

This example reads the signed-in Microsoft Graph profile for a fake connection.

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

Successful response:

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

## `write_high` confirmation example

High-risk write operations use two invoke calls. The first call requests a confirmation and creates a
sanitized preview for the exact payload.

```json
{
  "operation": "graph.mail.send",
  "connection_id": "mconn_fake_doc_example_00000000",
  "application": "Outlook Mail",
  "service": "graph",
  "api_family": "microsoft_graph",
  "risk_level": "write_high",
  "payload": {
    "to": ["recipient@example.test"],
    "subject": "Project update",
    "body": "This fake example contains no token material."
  }
}
```

Confirmation-required response:

```json
{
  "operation": "graph.mail.send",
  "success": false,
  "audit_id": null,
  "result": {},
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

After the user approves the confirmation, call the same operation again with the unchanged payload and the
matching confirmation object.

```json
{
  "operation": "graph.mail.send",
  "connection_id": "mconn_fake_doc_example_00000000",
  "payload": {
    "to": ["recipient@example.test"],
    "subject": "Project update",
    "body": "This fake example contains no token material."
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
  "operation": "graph.mail.send",
  "success": true,
  "audit_id": "maudit_fake_doc_example_00000001",
  "result": {
    "message_id": "message_fake_doc_example"
  },
  "error": null,
  "confirmation": null,
  "metadata": {}
}
```

Confirmations are one-time use. If the payload changes, the confirmation expires, or the confirmation was
already consumed, the service rejects the invocation.

## Error response example

All controlled invoke failures use the same response envelope with `success: false` and an `error` object.
For example, a connection missing Microsoft Graph `User.Read` permission returns:

```json
{
  "operation": "graph.me.get",
  "success": false,
  "audit_id": null,
  "result": {},
  "error": {
    "code": "MISSING_PERMISSION",
    "message": "Microsoft connection is missing required permissions.",
    "details": {
      "required_scopes": ["User.Read"],
      "missing_scopes": ["User.Read"]
    }
  },
  "confirmation": null,
  "metadata": {}
}
```

Validation, connection-policy, permission, and confirmation failures happen before adapter execution and therefore
return `audit_id: null`. Once the service creates the `started` audit immediately before adapter dispatch, every
success or failure response includes the same `maudit_...` ID so operators can correlate execution attempts without
exposing token material.

## Destructive operations

Destructive operations are blocked by default. With the default
`LANGFLOW_MICROSOFT_DESTRUCTIVE_OPERATIONS_ENABLED=false`, delete-style operations return
`OPERATION_NOT_ALLOWED` and the adapter is not called, even if the operation has a confirmation contract.
Enable destructive execution only by explicit deployment policy and only with a user-visible confirmation step.

## Secret handling

The connector service sanitizes response bodies and previews. The following values must never appear in
request examples, responses, audit context, logs, or flow JSON:

- Access tokens
- Refresh tokens
- Encrypted refresh-token material
- Bearer authorization headers
- Microsoft client secrets
- Internal connector API keys
