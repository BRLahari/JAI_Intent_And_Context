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
