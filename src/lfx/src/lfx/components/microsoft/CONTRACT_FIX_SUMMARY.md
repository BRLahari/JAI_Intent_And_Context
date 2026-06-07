# Microsoft Connector Contract Fix Summary

This summary documents the final Microsoft connector component contract for downstream application component teams. It is a contract reference only; application teams should keep implementation details inside their owned application folders and call the connector service through the shared client.

## Fixed files

The contract repair is represented by these Microsoft connector files and folders:

- `src/lfx/src/lfx/components/microsoft/README.md` — canonical component-team usage, invoke envelope, response envelope, confirmation handshake, security rules, and operation onboarding guidance.
- `src/lfx/src/lfx/components/microsoft/CONTRACT_FIX_PLAN.md` — scope-control plan for the contract fix sequence.
- `src/lfx/src/lfx/components/microsoft/CONTRACT_FIX_SUMMARY.md` — final downstream summary for application component teams.
- `src/lfx/src/lfx/components/microsoft/_shared/` — shared API-family, service-name, risk, phase, schema, permission, confirmation, audit, and error contract helpers.
- `src/lfx/src/lfx/components/microsoft/connector_client/` — shared client surface that application components must use for Microsoft connector invokes.
- `src/lfx/src/lfx/components/microsoft/connector_service/` — backend-owned connector service surface, operation registry, adapters, OAuth, confirmation, policy, audit, state, and token handling.
- `src/lfx/src/lfx/components/microsoft/examples/` — sanitized example request fixtures using the final contract envelope.
- `src/lfx/src/lfx/components/microsoft/<application>/` — application-owned component folders for downstream teams.

## New application folders

Application component code must be organized by machine-readable application folder. The allowed downstream application folders are:

- `src/lfx/src/lfx/components/microsoft/outlook_mail/`
- `src/lfx/src/lfx/components/microsoft/calendar/`
- `src/lfx/src/lfx/components/microsoft/sharepoint/`
- `src/lfx/src/lfx/components/microsoft/teams/`
- `src/lfx/src/lfx/components/microsoft/excel/`
- `src/lfx/src/lfx/components/microsoft/todo/`
- `src/lfx/src/lfx/components/microsoft/onedrive/`
- `src/lfx/src/lfx/components/microsoft/planner/`
- `src/lfx/src/lfx/components/microsoft/onenote/`
- `src/lfx/src/lfx/components/microsoft/bookings/`
- `src/lfx/src/lfx/components/microsoft/powerbi/`
- `src/lfx/src/lfx/components/microsoft/fabric/`
- `src/lfx/src/lfx/components/microsoft/dataverse/`
- `src/lfx/src/lfx/components/microsoft/dynamics/`

## Final request envelope using `params` and `body`

All application components must invoke Connector Service operations with the final request envelope. Query-string style controls belong in `params`; operation input documents belong in `body`.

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
    "select": "id,subject,from,receivedDateTime,webLink"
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
    "mock": true
  }
}
```

Request envelope rules:

- Do not use a top-level `payload` field in new application component code, tests, docs, or examples.
- Do not put OAuth codes, access tokens, refresh tokens, encrypted tokens, connector API keys, client secrets, or raw credentials in `params`, `body`, `confirmation`, or `context`.
- Do not let application components compose arbitrary Microsoft API URLs, hosts, paths, or headers.
- Use the registry operation's declared `application`, `service`, `api_family`, `risk_level`, and `required_scopes` metadata.

## Final response envelope using `ok` and `data`

All Connector Service responses use `ok` for the normalized success flag and `data` for business output.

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
        "id": "message_mock_001",
        "subject": "Quarterly planning",
        "from": {
          "emailAddress": {
            "address": "sender@example.invalid",
            "name": "Mock Sender"
          }
        },
        "receivedDateTime": "2026-07-01T14:00:00Z",
        "webLink": "https://example.invalid/messages/message_mock_001"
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

Response envelope rules:

- Application components must read business output from `data`.
- New application component code, tests, docs, and examples must not use root `success` or root `result` response fields.
- Confirmation challenges return `ok=false`, `requires_confirmation=true`, an error code such as `CONFIRMATION_REQUIRED`, and a `confirmation` object containing the service-generated confirmation identifiers and payload hash.
- Application components must not generate, recalculate, alter, or guess confirmation payload hashes.

## Operation count by phase/application

The static registry in `src/lfx/src/lfx/components/microsoft/connector_service/registry/operations.py` currently contains **86 operations total**.

| Phase | Application | Operation count |
| --- | --- | ---: |
| Phase 1 | `outlook_mail` | 9 |
| Phase 1 | `calendar` | 7 |
| Phase 1 | `sharepoint` | 8 |
| Phase 1 | `teams` | 6 |
| Phase 1 total |  | 30 |
| Phase 2 | `excel` | 7 |
| Phase 2 | `todo` | 6 |
| Phase 2 | `onedrive` | 8 |
| Phase 2 | `planner` | 7 |
| Phase 2 total |  | 28 |
| Phase 3 | `dataverse` | 6 |
| Phase 3 | `dynamics` | 5 |
| Phase 3 | `bookings` | 5 |
| Phase 3 | `powerbi` | 6 |
| Phase 3 | `fabric` | 6 |
| Phase 3 total |  | 28 |
| All phases total |  | 86 |

`onenote` is an allowed downstream application folder, but the static registry currently has no OneNote operations in the 86-operation set.

## Test commands run

Run this full final quality gate before handing Microsoft application work to downstream teams:

```bash
uv run pytest src/backend/tests/unit/components/microsoft/test_operation_registry.py
uv run pytest src/backend/tests/unit/components/microsoft/test_operation_registry_confluence_contract.py
uv run pytest src/backend/tests/unit/components/microsoft/test_contract_no_legacy_operations.py
uv run pytest src/backend/tests/unit/components/microsoft/test_contract_confluence_operation_set.py
uv run pytest src/backend/tests/unit/components/microsoft/test_invoke_contract_schema.py
uv run pytest src/backend/tests/unit/api/v1/test_microsoft_operations_route.py
uv run pytest src/backend/tests/unit/api/v1/test_microsoft_invoke_route.py
uv run pytest src/backend/tests/unit/api/v1/test_microsoft_connections_routes.py
uv run pytest src/backend/tests/unit/api/v1/test_microsoft_confirmation_routes.py
uv run pytest src/backend/tests/unit/api/v1/test_microsoft_audit_routes.py
uv run pytest src/backend/tests/unit/components/microsoft/test_invoke_pipeline.py
uv run pytest src/backend/tests/unit/components/microsoft/test_mock_adapter.py
uv run pytest src/backend/tests/unit/components/microsoft/test_connector_client.py
uv run pytest src/backend/tests/unit/components/microsoft/test_mock_connector_client.py
uv run pytest src/backend/tests/unit/components/microsoft/test_payload_hash.py
uv run pytest src/backend/tests/unit/components/microsoft/test_audit_service.py
uv run pytest src/backend/tests/unit/components/microsoft/test_confirmation_service.py
uv run pytest src/backend/tests/unit/components/microsoft/test_tenant_policy.py
uv run pytest src/backend/tests/unit/components/microsoft/test_token_crypto.py
uv run pytest src/backend/tests/integration/test_microsoft_connector_service_flow.py
uv run pytest src/backend/tests/integration/test_microsoft_connector_contract_e2e.py
uv run pytest src/backend/tests/unit/alembic/test_microsoft_connector_migration.py
uv run pytest src/backend/tests/unit/components/microsoft/test_examples_parse.py
uv run pytest src/backend/tests/unit/components/microsoft/test_docs_no_legacy_contract.py
uv run ruff check \
  src/lfx/src/lfx/components/microsoft \
  src/lfx/tests/unit/components/microsoft \
  src/backend/base/langflow/api/v1/microsoft.py \
  src/backend/base/langflow/api/v1/microsoft_dependencies.py \
  src/backend/base/langflow/services/database/models/microsoft_connector \
  src/backend/tests/unit/components/microsoft \
  src/backend/tests/unit/api/v1/test_microsoft* \
  src/backend/tests/integration/test_microsoft_connector*
```

Run LFX tests in the isolated `lfx` package environment so the package-boundary guard can prove `langflow` is not installed:

```bash
cd src/lfx
uv sync
uv run pytest tests/unit/components/microsoft
uv run pytest tests/unit/components/microsoft/test_application_folder_layout.py
```

Run these manual contract scans from the repository root:

```bash
rg -n "graph\.mail\.messages\.list|graph\.mail\.messages\.get|graph\.mail\.send|graph\.calendar\.events\.list|graph\.drive\.files\.list|dataverse\.rows\.update" . -g '!**/.git/**'
rg -n '\"(payload|success|result)\"' docs src/lfx/src/lfx/components/microsoft -g '*.md' -g '*.json' -g '*.http' -g '!**/.git/**'
```

The first scan should return no current public contract hits outside legacy planning material. The second scan may return explanatory text, nested non-invoke fields, or legacy-planning material, but current public Microsoft docs and examples must not use `payload` as the primary invoke field or root `success`/`result` as primary response fields.

## Known limitations

- `onenote` is an allowed downstream application folder, but it currently has no registered operations in the 86-operation static registry.
- This summary does not grant permission to add direct Microsoft API calls from application components; all Microsoft API dispatch remains connector-service-owned.
- This summary does not move OAuth, refresh-token, access-token, client-secret, confirmation, audit, or adapter execution responsibilities into application component code.
- Operation names are stable public contracts. Renaming, removing, or changing shipped operation names requires a compatibility plan rather than an in-place edit.

## Step 13 downstream handoff rules

This section is the Step 13 handoff artifact for downstream Microsoft application component teams. `README.md` remains the stable developer-facing contract documentation; this summary carries the downstream-team rules that must be copied into planning notes, PR descriptions, and review checklists for application work.

### Allowed application list

Application component code must live under one of these exact application folders and must use the matching machine-readable `application` value:

| Application value | Component folder |
| --- | --- |
| `outlook_mail` | `src/lfx/src/lfx/components/microsoft/outlook_mail/` |
| `calendar` | `src/lfx/src/lfx/components/microsoft/calendar/` |
| `sharepoint` | `src/lfx/src/lfx/components/microsoft/sharepoint/` |
| `teams` | `src/lfx/src/lfx/components/microsoft/teams/` |
| `excel` | `src/lfx/src/lfx/components/microsoft/excel/` |
| `todo` | `src/lfx/src/lfx/components/microsoft/todo/` |
| `onedrive` | `src/lfx/src/lfx/components/microsoft/onedrive/` |
| `planner` | `src/lfx/src/lfx/components/microsoft/planner/` |
| `onenote` | `src/lfx/src/lfx/components/microsoft/onenote/` |
| `bookings` | `src/lfx/src/lfx/components/microsoft/bookings/` |
| `powerbi` | `src/lfx/src/lfx/components/microsoft/powerbi/` |
| `fabric` | `src/lfx/src/lfx/components/microsoft/fabric/` |
| `dataverse` | `src/lfx/src/lfx/components/microsoft/dataverse/` |
| `dynamics` | `src/lfx/src/lfx/components/microsoft/dynamics/` |

`graph_connection`, `connector_client`, and `connector_service` are service/client infrastructure folders, not public downstream application folders.

### Operation naming rule

Operation names must be stable application-level public contracts in the form `<application-prefix>.<verb_object>`, such as `outlook.search_emails`, `calendar.create_event`, `todo.create_task`, or `powerbi.refresh_dataset`.

Downstream teams must not create service-level public operation names such as `graph.*`, `powerbi_rest.*`, `fabric_rest.*`, or `dataverse_web_api.*`. Renaming, removing, or changing shipped operation names requires a compatibility plan rather than an in-place edit.

### `service`/`api_family` routing metadata rule

`service` and `api_family` are Connector Service routing metadata for registry entries, policy checks, adapters, audit records, and mock coverage. They are not operation names and must not be composed into public names.

Application components must use the registry operation's declared `application`, `service`, `api_family`, `risk_level`, and `required_scopes` metadata when invoking an operation. Components must not invent routing metadata or infer Microsoft API hosts from user input.

### `MicrosoftConnectorClient` invoke rule

All application components must call the Connector Service through `MicrosoftConnectorClient` using `POST /api/v1/microsoft/invoke`. Tests may use `MockMicrosoftConnectorClient` with the same constructor and async invoke shape.

Invokes must use the final envelope:

- `params` for query-string style controls.
- `body` for operation input documents.
- `confirmation` only for service-issued confirmation identifiers and payload hashes.
- `context` only for sanitized request context.

New application component code, tests, docs, and examples must not use a top-level `payload` request field, root `success` response field, or root `result` response field. Components must read business output from response `data`.

### No-direct-Microsoft-API rule

Application components must not directly call Microsoft Graph, Power BI REST, Fabric REST, Dataverse Web API, or any other Microsoft API endpoint. Components must not accept arbitrary Microsoft API URLs, hosts, paths, or headers for routing.

Live Microsoft API dispatch, fixed service base URLs, adapter execution, retry behavior, response normalization, audit, and policy enforcement remain Connector Service responsibilities.

### No-OAuth/token/secret-handling rule

Application components must not implement or handle OAuth authorization code exchange, token refresh, token storage, token encryption, access tokens, refresh tokens, encrypted tokens, connector API keys, client secrets, or raw Microsoft credentials.

Do not put OAuth codes, access tokens, refresh tokens, encrypted tokens, connector API keys, client secrets, raw credentials, or unsanitized Microsoft data in `params`, `body`, `confirmation`, `context`, component inputs, frontend state, saved flow JSON, examples, fixtures, logs, or audit summaries. Components should store only durable non-secret identifiers such as `connection_id`.

### Confirmation-flow rule

Operations registered with `requires_confirmation=True`, typically `risk_level="write_high"` or `risk_level="destructive"`, must implement the Connector Service confirmation flow:

1. The component invokes the operation with the final `params` and `body`.
2. The service validates connection ownership, scopes, risk policy, and operation metadata.
3. The service returns `ok=false`, `requires_confirmation=true`, `error.code="CONFIRMATION_REQUIRED"`, and a `confirmation` object containing `confirmation_id`, `payload_hash`, `expires_at`, and a sanitized message.
4. The UI or agent approval flow asks the user to approve the exact operation details.
5. The component retries the same operation with the same `params` and `body`, plus `confirmation.confirmation_id` and `confirmation.payload_hash`.
6. The service verifies operation match, ownership, approval, TTL, single-use state, and body hash before adapter execution.

Application components must not generate, recalculate, alter, guess, or bypass confirmation payload hashes. Destructive operations must stay behind confirmation and deployment policy.

### Required PR test checklist

Every downstream application component PR must include evidence for this exact checklist:

- Operation schema tests for registered request fields, response fields, application value, operation name, `service`, `api_family`, `risk_level`, `required_scopes`, phase, and mock support.
- Mock client tests using `MockMicrosoftConnectorClient` or the shared mock connector path, with no live Microsoft network calls.
- Confirmation-required tests for every `requires_confirmation=True`, `write_high`, or `destructive` operation path.
- Missing-permission tests for required-scope failures.
- Normalized-response tests that assert `ok`/`data` envelopes and reject legacy root `success`/`result` usage.
- Docs and sanitized examples updates that show `params`/`body` request fields, `ok`/`data` response fields, fake identifiers, and no secrets.

Downstream implementation checklist:

- Keep component class names, `name` attributes, input names, output names, and input types stable once shipped.
- Use a durable `connection_id` input and never expose connector API keys or Microsoft credentials in flow JSON.
- Keep one user-facing job per component; split broad components before adding unrelated inputs.
- Mirror application tests under the matching Microsoft application test folder.
- Update sanitized docs and examples whenever a component adds or changes operation coverage.
