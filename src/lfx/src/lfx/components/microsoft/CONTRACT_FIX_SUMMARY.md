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

`src/lfx/src/lfx/components/microsoft/e2e_testing/` is present in the static registry as a connector-service validation harness, but it is not an allowed downstream application component folder.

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

The static registry in `src/lfx/src/lfx/components/microsoft/connector_service/registry/operations.py` currently contains **91 operations total**.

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
| Phase 3 | `e2e_testing` | 5 |
| Phase 3 total |  | 33 |
| All phases total |  | 91 |

`onenote` is an allowed downstream application folder, but the static registry currently has no OneNote operations in the 91-operation set.

## Test commands run

The contract-fix validation commands are:

```bash
uv run pytest src/backend/tests/unit/components/microsoft/test_examples_parse.py
uv run pytest src/backend/tests/unit/components/microsoft/test_docs_no_legacy_contract.py
uv run ruff check src/backend/tests/unit/components/microsoft/test_docs_no_legacy_contract.py
python - <<'PY'
from collections import Counter
from pathlib import Path
import re

source = Path("src/lfx/src/lfx/components/microsoft/connector_service/registry/operations.py").read_text()
entries = []
for part in source.split("_spec(")[1:]:
    if not part.lstrip().startswith('"'):
        continue
    match = re.match(r'\s*"([^"]+)",\s*\n\s*"([^"]+)"', part)
    phase = re.search(r"OperationPhase\.(PHASE_\d+)", part)
    if match and phase:
        entries.append((match.group(1), match.group(2), phase.group(1)))

print(len(entries))
print(Counter(phase for _, _, phase in entries))
print(Counter((phase, application) for _, application, phase in entries))
PY
```

## Known limitations

- The static registry includes `e2e_testing` operations for connector-service validation, but downstream application component teams must not use `e2e_testing` as an application folder or production operation namespace.
- `onenote` is an allowed downstream application folder, but it currently has no registered operations in the 91-operation static registry.
- This summary does not grant permission to add direct Microsoft API calls from application components; all Microsoft API dispatch remains connector-service-owned.
- This summary does not move OAuth, refresh-token, access-token, client-secret, confirmation, audit, or adapter execution responsibilities into application component code.
- Operation names are stable public contracts. Renaming, removing, or changing shipped operation names requires a compatibility plan rather than an in-place edit.

## Instructions for downstream application component teams

1. All application component code must live under `src/lfx/src/lfx/components/microsoft/<application>/`.
2. `application` must be one of: `outlook_mail`, `calendar`, `sharepoint`, `teams`, `excel`, `todo`, `onedrive`, `planner`, `onenote`, `bookings`, `powerbi`, `fabric`, `dataverse`, `dynamics`.
3. Operation names must be application-level names such as `outlook.search_emails`, `calendar.list_events`, `todo.create_task`.
4. `service` and `api_family` are Connector Service routing metadata only, not operation names.
5. All components must call the Connector Service through `MicrosoftConnectorClient` via `POST /api/v1/microsoft/invoke`.
6. Components must not directly call Microsoft Graph, Power BI REST, Fabric REST, or Dataverse Web API.
7. Components must not handle OAuth code, access token, refresh token, or client secret.
8. `write_high` and `destructive` operations must implement the confirmation flow.
9. Every component PR must include operation schema tests, mock client tests, confirmation-required tests, missing-permission tests, normalized-response tests, and docs updates.

Downstream implementation checklist:

- Keep component class names, `name` attributes, input names, output names, and input types stable once shipped.
- Use a durable `connection_id` input and never expose connector API keys or Microsoft credentials in flow JSON.
- Keep one user-facing job per component; split broad components before adding unrelated inputs.
- Mirror application tests under the matching Microsoft application test folder.
- Update sanitized docs and examples whenever a component adds or changes operation coverage.
