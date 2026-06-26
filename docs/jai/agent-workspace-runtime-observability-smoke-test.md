# Agent Workspace Runtime Observability Smoke Test

This checklist gives reviewers a repeatable manual path for validating the runtime Guardrails/Evidence bridge in Agent Workspace. It is intentionally lightweight and tenant-local: do not wire it into CI, and do not require shared external database, Knowledge Base, or policy-service credentials.

## Scope and assumptions

- Run the Langflow backend and frontend with an authenticated user that can open Agent Workspace for a public flow.
- Use a public Agent Workspace flow that includes:
  - a Policies-protected tool that can produce both an allowed tool call and a blocked tool call;
  - a SQL Database component configured against non-sensitive test data; and
  - a Knowledge Base retrieval path configured against non-sensitive test documents.
- Initial runtime evidence integrations are intentionally narrow: SQL Database and Knowledge Base retrieval only.
- Other connector or data-source components are not instrumented unless a later change explicitly adds support for them.
- Runtime stream refresh should preserve the current right-side inspector tab and panel layout while refreshing the active tab data.

## Expected runtime events

Reviewers may verify the UI and, when useful, the sanitized run event stream or backend event list. The bridge should emit these event names:

- `guardrail.check.updated`
- `evidence.source.created`

## Manual browser checklist

### 1. Policies pass

1. Create or open a public Agent Workspace that contains a Policies-protected tool.
2. Send a prompt that triggers an allowed tool call.
3. Open the right-side inspector panel and select the Guardrails tab.
4. Confirm the Policy & Guardrail Center shows a passing check or event for the allowed tool call.
5. Confirm the check/event uses safe display text and does not expose raw tool arguments, payloads, or secrets.

### 2. Policies failed

1. In the same workspace, send a prompt that violates the configured policy for the protected tool.
2. Confirm the tool response remains a structured error rather than an unhandled exception or raw provider/tool payload.
3. Open the right-side Guardrails tab.
4. Confirm the Guardrails tab shows a failed check or event with a safe, reviewer-readable reason.
5. Confirm raw arguments, raw tool payloads, credentials, tokens, and other secrets are not visible in the chat response, Guardrails tab, run events, or stream payloads.

### 3. SQL evidence

1. Send a prompt that triggers the SQL Database component against non-sensitive test data.
2. Open the right-side Evidence tab.
3. Confirm an evidence source appears as a table or query source.
4. Confirm the evidence source includes a `queryHash` value.
5. Confirm raw SQL text does not appear in the Evidence tab, chat response metadata, run events, or stream payloads.

### 4. Knowledge Base evidence

1. Send a prompt that retrieves from a configured Knowledge Base.
2. Open the right-side Evidence tab.
3. Confirm an evidence source with type/source `knowledge_base` appears.
4. Confirm rank, score, and source identifiers appear when they are safe for the reviewer tenant.
5. Confirm retrieved chunk text does not appear in the Evidence tab, chat response metadata, run events, or stream payloads.

### 5. No company data

1. Send a prompt that the model can answer without a database, Knowledge Base, document, or other company-data source.
2. Open the right-side Evidence tab.
3. Confirm the Evidence tab displays the empty-state message:

   ```text
   No company data was referenced for this answer.
   ```

4. Confirm no stale SQL or Knowledge Base evidence from a previous prompt remains attached to the new answer.

### 6. Stream refresh and layout preservation

1. Select the Evidence tab in the right-side inspector.
2. While the Evidence tab is active, send a prompt that triggers a SQL Database or Knowledge Base source.
3. Confirm the Evidence tab refreshes as the run stream receives the new `evidence.source.created` update.
4. Confirm the inspector remains on the Evidence tab and the panel layout is not reset.
5. Select the Guardrails tab in the right-side inspector.
6. While the Guardrails tab is active, send a prompt that triggers an allowed or blocked policy check.
7. Confirm the Guardrails tab refreshes as the run stream receives the new `guardrail.check.updated` update.
8. Confirm the inspector remains on the Guardrails tab and the panel layout is not reset.

## Optional API/Postman-style spot checks

These calls are optional companions to the browser flow. Replace placeholders with values from the reviewer environment and use an authenticated session or bearer token. The responses should be sanitized and should not include raw SQL, retrieved chunk text, raw tool arguments, raw payloads, or secrets.

```http
GET {{baseUrl}}/api/v1/workspace/runs/{{runId}}/guardrails
Authorization: Bearer {{token}}
```

Expected high-level result:

- `checks[]` or `events[]` includes the pass or failed policy check.
- Failed checks include a safe reason.
- Raw tool arguments, raw payloads, credentials, and secrets are absent.

```http
GET {{baseUrl}}/api/v1/workspace/runs/{{runId}}/evidence
Authorization: Bearer {{token}}
```

Expected high-level result:

- SQL prompts produce a table or query evidence source with `queryHash` and no raw SQL.
- Knowledge Base prompts produce a `knowledge_base` source with safe rank, score, or source identifiers when available and no retrieved chunk text.
- Prompts that do not use company data return no evidence sources, allowing the UI to show the empty-state message.

```http
GET {{baseUrl}}/api/v1/workspace/runs/{{runId}}/events/stream
Authorization: Bearer {{token}}
Accept: text/event-stream
```

Expected high-level result:

- Guardrail updates are observable as sanitized `guardrail.check.updated` events.
- Evidence updates are observable as sanitized `evidence.source.created` events.
- Event payloads do not expose raw SQL, retrieved chunk text, raw tool arguments, raw payloads, or secrets.

## Optional Playwright manual spec template

If a reviewer wants to automate this locally, keep the spec skipped/manual by default and provide tenant-specific setup through environment variables or fixtures. Do not make CI depend on external tenant, database, Knowledge Base, or policy credentials.

```ts
// src/frontend/tests/manual/agent-workspace-runtime-observability.smoke.spec.ts
// Manual-only template. Keep skipped unless the local environment provides:
// - AGENT_WORKSPACE_PUBLIC_FLOW_ID
// - Auth/session setup for a user who can open that public flow
// - Test SQL Database, Knowledge Base, and policy fixtures with non-sensitive data

import { test, expect } from "@playwright/test";

test.describe.skip("Agent Workspace runtime observability smoke", () => {
  test("guardrails and evidence bridge stays sanitized and refreshes in place", async ({ page }) => {
    const flowId = process.env.AGENT_WORKSPACE_PUBLIC_FLOW_ID;
    test.skip(!flowId, "Set AGENT_WORKSPACE_PUBLIC_FLOW_ID for the manual smoke test.");

    await page.goto(`/workspace/${flowId}/`);

    // Policies pass: send an allowed prompt, open Guardrails, expect a pass row/event.
    // Policies failed: send a blocked prompt, expect structured error and safe failed reason.
    // SQL evidence: send SQL prompt, open Evidence, expect table/query source and queryHash, no raw SQL.
    // Knowledge Base evidence: send KB prompt, expect knowledge_base source, safe identifiers, no chunk text.
    // No company data: send generic prompt, expect the documented empty-state message.
    // Stream refresh: keep Evidence/Guardrails selected while sending prompts and assert the selected tab persists.

    await expect(page.getByText("No company data was referenced for this answer.")).toBeVisible();
  });
});
```

---

# Agent tool-calling and Workspace Memory smoke test

This additional checklist covers two Agent Workspace runtime regressions:

1. **Tool-calling assistant message regression** — the final assistant response after an Agent tool call must render in MainPanel and be returned by the workspace messages API.
2. **Memory tab runtime entry** — tools/components that intentionally emit runtime memory observations must populate the right-side Memory tab through `WorkspaceMemoryEntry` rows.

## Chat history memory vs. Workspace Memory tab

Chat history memory is not the same thing as the Agent Workspace **Memory** tab.

- Chat history memory is conversation context passed back into an Agent, controlled by settings such as `n_messages`.
- The Workspace Memory tab reads persisted `WorkspaceMemoryEntry` rows for a workspace run.
- Therefore, a memory tool/component must call the workspace observability writer, such as `emit_memory_entry` or `emit_memory_entry_nowait`, for the Memory tab to show a runtime memory observation.

Do not add public client-write REST endpoints for workspace memory. Memory observations should be emitted server-side by runtime components/tools while a workspace observation context is active.

## Minimal custom component: Workspace Memory Probe

Use this component as the Agent tool for deterministic manual smoke testing. It stores values in a small local JSON file for recall and emits a workspace memory observation only for mutating memory operations.

```python
from __future__ import annotations

import json
from pathlib import Path

from lfx.custom import Component
from lfx.io import DropdownInput, MessageTextInput, Output
from lfx.schema.message import Message

_STORE_PATH = Path("/tmp/workspace_memory_probe_store.json")
_READ_OPERATIONS = {"retrieve", "get", "recall", "read"}
_WRITE_OPERATIONS = {"store", "write", "update"}
_DELETE_OPERATIONS = {"clear", "delete"}


class WorkspaceMemoryProbe(Component):
    display_name = "Workspace Memory Probe"
    description = "Stores or recalls a deterministic key/value pair for Agent Workspace smoke tests."
    icon = "database"
    name = "WorkspaceMemoryProbe"

    inputs = [
        DropdownInput(
            name="operation",
            display_name="Operation",
            options=["store", "recall", "update", "delete", "clear"],
            value="store",
            tool_mode=True,
        ),
        MessageTextInput(name="memory_key", display_name="Memory Key", tool_mode=True),
        MessageTextInput(name="memory_value", display_name="Memory Value", required=False, tool_mode=True),
    ]
    outputs = [
        Output(
            name="workspace_memory_probe",
            display_name="Workspace Memory Probe",
            method="workspace_memory_probe",
        ),
    ]

    def _get_workspace_context(self):
        try:
            from lfx.observability.workspace import get_workspace_observation_context
        except Exception:
            return None
        return get_workspace_observation_context()

    def _emit_memory_observation(self, memory_key: str, memory_value: str, operation: str) -> None:
        if operation in _READ_OPERATIONS or self._get_workspace_context() is None:
            return
        try:
            from lfx.observability.workspace import emit_memory_entry_nowait
        except Exception:
            return
        emit_memory_entry_nowait(
            memory_key,
            value=memory_value,
            scope="run",
            operation=operation,
            source="workspace_memory_probe",
            metadata={"component": "WorkspaceMemoryProbe"},
        )

    def _read_store(self) -> dict[str, str]:
        if not _STORE_PATH.exists():
            return {}
        return json.loads(_STORE_PATH.read_text(encoding="utf-8") or "{}")

    def _write_store(self, data: dict[str, str]) -> None:
        _STORE_PATH.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")

    def workspace_memory_probe(self) -> Message:
        operation = (self.operation or "store").strip().lower()
        memory_key = (self.memory_key or "memory_smoke_code").strip() or "memory_smoke_code"
        memory_value = (self.memory_value or "ORCHID-731").strip() or "ORCHID-731"
        store = self._read_store()

        if operation in _WRITE_OPERATIONS:
            store[memory_key] = memory_value
            self._write_store(store)
            self._emit_memory_observation(memory_key, memory_value, operation)
            return Message(text=f"MEM_STORED: {memory_key}={memory_value}")

        if operation in _DELETE_OPERATIONS:
            old_value = store.pop(memory_key, "")
            self._write_store(store)
            self._emit_memory_observation(memory_key, old_value, "delete")
            return Message(text=f"MEM_CLEARED: {memory_key}")

        recalled_value = store.get(memory_key, "MEM_NOT_FOUND")
        return Message(text=f"MEM_RECALLED: {memory_key}={recalled_value}")
```

## Manual smoke workflow

Build this flow:

```text
Chat Input
  -> Agent
       -> Tools: Workspace Memory Probe
  -> Chat Output
```

Agent settings:

- `n_messages = 0`
- `max_iterations = 3`
- `handle_parsing_errors = false`
- `add_current_date_tool = false`
- `add_calculator_tool = false`
- `stream = true`

Agent instructions:

```text
You have exactly one tool: Workspace Memory Probe.
When the user asks to store memory, call the tool with operation="store".
When the user asks to recall memory, call the tool with operation="recall".
Do not use chat history for recall.
Do not use SQL, Knowledge Base, Policies, files, date, or calculator.
Return concise answers and always append "Company data used: no."
```

## Prompt 1: store

Prompt:

```text
Store memory_key=memory_smoke_code with memory_value=ORCHID-731.
```

Expected MainPanel assistant answer:

```text
MEM_STORED: memory_smoke_code=ORCHID-731
Company data used: no.
```

Expected Memory tab item:

- key: `memory_smoke_code`
- value: `ORCHID-731`
- operation: `store`
- source is not expected to be visible in the Memory tab; verify `workspace_memory_probe` through the `memory.entry.created` event payload instead.

## Prompt 2: recall

Prompt:

```text
Recall memory_key=memory_smoke_code.
```

Expected MainPanel assistant answer includes:

```text
ORCHID-731
Company data used: no.
```

Expected Memory tab behavior:

- The `memory_smoke_code` item from the store step is still present.
- Recall does not create a new Memory tab entry unless the component emits a memory observation for recall. The probe above intentionally emits only for `store`, `update`, and `delete`.

## Assistant message swallowing regression assertion

For both store and recall prompts:

- The final assistant response must render in MainPanel after the tool call.
- The final assistant response must not be replaced by an empty assistant bubble.
- Trace may contain Agent Steps or tool-status events.
- Raw/partial Agent Steps must not render as user-visible assistant chat bubbles.

## Postman/API checks

Replace `{runId}` with the workspace run id used in the smoke test.

- `GET /api/v1/workspace/runs/{runId}/messages`
  - includes assistant messages for store and recall.
- `GET /api/v1/workspace/runs/{runId}/memory`
  - includes at least the store entry with key `memory_smoke_code` and value `ORCHID-731`.
- `GET /api/v1/workspace/runs/{runId}/events?event_type=memory.entry.created`
  - includes a `memory.entry.created` event for the store entry.
- `GET /api/v1/workspace/runs/{runId}/trace`
  - may include Agent Steps trace events, but those trace events must not suppress final assistant messages.

## Expected screenshots/assertions

Capture screenshots or test assertions for:

1. MainPanel after store: final assistant answer is visible and includes `MEM_STORED: memory_smoke_code=ORCHID-731`.
2. Memory tab after store: `memory_smoke_code`, `ORCHID-731`, and `store` are visible; `workspace_memory_probe` is verified from the `memory.entry.created` event payload, not the Memory tab UI.
3. MainPanel after recall: final assistant answer is visible and includes `ORCHID-731`.
4. Trace after either prompt: Agent Steps/tool trace entries may be present, but there is no empty assistant chat bubble created from the partial Agent Steps update.
