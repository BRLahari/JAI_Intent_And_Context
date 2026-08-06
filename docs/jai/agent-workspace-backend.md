# Agent Workspace Backend APIs

## API mount, authentication, and non-disclosure

The workspace router has the local prefix `/workspace` and is included in the versioned API router, so the public mount point is `/api/v1/workspace`. Every route requires `CurrentActiveUser`, including the schema-hidden registration check at `GET /api/v1/workspace`.

Workspace reads and writes do not disclose foreign resources:

- Owner/private workspace routes use the real owned `flow_id` in the URL and require that flow to belong to the current active user. Existing owner/private behavior is unchanged.
- Shared/public workspace routes use the public source flow identifier as `source_flow_id` in the URL. The server verifies that source flow is public, then derives the current user's virtual workspace persistence flow id from `current_user.id + source_flow_id`.
- Shared/public conversation sessions use that derived virtual flow id as the stable default session id. The default row still displays `Default Session` until the user renames it; renames update only display metadata and do not rewrite `MessageTable.session_id` or `WorkspaceRun.session_id`.
- The client must never send, store, replay, or authorize with the virtual workspace flow id. It may receive sanitized provenance metadata for display, but the authoritative storage id is always derived server-side.
- Shared sessions, shared runs, and shared message rows are isolated by the pair `current_user.id + source_flow_id`; two authenticated users opening the same public flow receive different virtual workspace namespaces.
- Anonymous and AUTO_LOGIN fallback users are explicitly gated for shared persistence. They may keep local-only/ephemeral UI state, but they must not list, create, rename, or delete server-side shared workspace sessions or runs until a real authenticated identity is present.
- Flow-scoped operations require either the real owned flow id for owner/private routes or the verified public `source_flow_id` for shared routes.
- Run-scoped operations require the run's flow to belong to the current active user or to the server-derived shared virtual namespace for that user/source-flow pair. The public run APIs also require `WorkspaceRun.created_by` to match the current user.
- Approval resolution joins the approval to its run and owning flow before mutation.
- Memory rollback verifies generic run access first, then verifies that the memory entry belongs to that run.
- Foreign flows, private flows opened through shared routes, non-public source flows, runs, approvals, and memory entries return `404 Run not found` or an equivalent non-leaking not-found response rather than revealing whether the resource exists. AUTO_LOGIN/anonymous shared-persistence attempts return the explicit gated authentication response and do not fall through to owner/private workspace routes.
- The optional `tenant_id` evidence-scope filter and client-supplied run context never expand access. Tenant and scope access are derived or validated from trusted server-side identity.


## Focused backend workspace test commands

Run backend-focused workspace tests from a prepared `uv` workspace so the
`langflow-base` package and backend test-only dependencies are installed instead
of relying on ad hoc `PYTHONPATH` tweaks. The backend API test `conftest.py`
imports `asgi_lifespan.LifespanManager`, so the active environment must include
the repository `dev` dependency group (or the `langflow-base` package `dev`
group when working directly in that subpackage). `asgi-lifespan` is declared in
both the root workspace `dev` dependency group and `src/backend/base`'s `dev`
dependency group; do not vendor it or skip the import.

Recommended one-time local setup:

```bash
uv sync --group dev
# If you are working only inside langflow-base and its package-local tests:
uv sync --group dev --package langflow-base
```

Canonical focused commands from the repository root:

```bash
uv run pytest src/backend/tests/unit/api/v1/test_workspace.py -q
uv run pytest src/backend/tests/unit/components/data_source/test_sql_executor.py -q
uv run pytest src/backend/tests/unit/components/files_and_knowledge/test_knowledge.py -q
uv run pytest src/backend/tests/unit/components/models_and_agents/policies/test_guarded_tool.py -q
```

Equivalent commands when your shell is already in `src/backend`:

```bash
uv run pytest tests/unit/api/v1/test_workspace.py -q
uv run pytest tests/unit/components/data_source/test_sql_executor.py -q
uv run pytest tests/unit/components/files_and_knowledge/test_knowledge.py -q
uv run pytest tests/unit/components/models_and_agents/policies/test_guarded_tool.py -q
```

Package-local workspace service tests under `src/backend/base/langflow/tests`
are not included in the root pytest `testpaths`, but they should still be run
through `uv` after syncing the `langflow-base` dev group so `langflow` resolves
from the editable workspace package:

```bash
uv run --package langflow-base pytest src/backend/base/langflow/tests/services/workspace -q
# From src/backend, the same invocation is:
uv run --package langflow-base pytest base/langflow/tests/services/workspace -q
```

Avoid plain `pytest` for these checks in a fresh checkout. Plain `pytest` can use
a global Python environment that lacks `asgi-lifespan`, and running
`base/langflow/tests/...` without the editable `langflow-base` package can fail
with `ModuleNotFoundError: No module named 'langflow'`.

## Frontend page scope

The current `AgentWorkspacePage` frontend is public/shared-only. It opens `/workspace/:id/` as a public flow, requires a `PUBLIC` source flow, and uses the shared session list/create/rename/delete hooks.

The owner/private backend routes documented below exist and remain supported, but they are not wired into `AgentWorkspacePage` yet. Future private workspace support should add separate frontend routing and owner/private hooks rather than changing these backend route semantics.

## Shared run ids and generic runtime authorization

After `POST /api/v1/workspace/shared/flows/{source_flow_id}/runs` succeeds, the returned run id is a normal workspace run id for the generic runtime endpoints under `/api/v1/workspace/runs/{run_id}/...`. Clients should use that `run_id` for runtime detail, TopBar, messages, events, ops, trace, guardrails, evidence, export, stream, attachment, memory, approvals, cancel, and safe display-field update calls rather than switching to a shared-route URL shape. `PATCH /api/v1/workspace/runs/{run_id}` supports both owner/private runs and current-user persisted shared/public runs, but only for allowlisted display fields. Shared session rename/delete routes remain the shared-safe way to mutate shared session list state.

Generic run authorization supports two access modes:

1. **Owner/private real-flow run ownership.** The verifier accepts a run when its real `WorkspaceRun.flow_id` belongs to the current active user and `WorkspaceRun.created_by` matches that user.
2. **Shared/public virtual-flow namespace ownership.** If owner/private access does not match, the verifier checks shared-runtime access by reading the run metadata `source_flow_id` / `sourceFlowId`, verifying the current user, verifying that the source flow is still public, deriving the virtual workspace flow id with the server-side `compute_virtual_flow_id(current_user.id, source_flow_id)`, and matching that derived id to the persisted `WorkspaceRun.flow_id`.

The client must not pass, persist, replay, or rely on `virtual_flow_id` as an authority. The server may expose sanitized provenance for display, but authorization never trusts a client-provided virtual flow id. `source_flow_id` is also not a generic runtime path parameter: it is used only by the shared flow session/run list/create/rename/delete routes. Once a shared run is created, generic `/api/v1/workspace/runs/{run_id}/...` endpoints validate shared runtime access through persisted run metadata, the current user, the source flow's public status, and the server-derived virtual flow id. Client-provided virtual-flow, source-flow, user, tenant, or scope identifiers must never expand access or override the server-derived namespace.

Shared/public runtime access remains non-disclosing. A run created by one authenticated user in a public flow's virtual namespace is not visible to another user opening the same public source flow, and runs whose source flow is no longer public are rejected. Cross-user access, non-public source flows, missing runs, and malformed shared metadata all return the same not-found behavior as owner/private failures rather than revealing which resource exists.

`POST /api/v1/workspace/runs/{run_id}/cancel` is a persisted soft-cancel state transition. It records the run as cancelled/failed for UI and stream compatibility, but it does not guarantee worker, background task, or external job termination unless a future execution-layer cancellation handle is explicitly implemented and tested.

Notification counts shown in run detail and the TopBar are attention counts, not unread counts. `notificationAttentionCount` and `notificationSummary.attentionCount` are derived from event levels that need user attention; they do not represent a notification read state.

## Implemented route inventory

All currently implemented routes are listed below. Detailed Phase 4–6 behavior remains documented in the later sections. The `GET /api/v1/workspace/runs/{run_id}/topbar` endpoint is the lightweight refresh contract for the always-visible `WorkspaceTopBar`: it returns only safe summary fields needed to refresh the persistent run chrome after stream, approval, metric, stage, or notification changes, and it does **not** replace `GET /api/v1/workspace/runs/{run_id}` for full run detail. See [Backend API - Get Workspace Run TopBar Summary](./agent-workspace-backend-run-topbar.md) for the complete contract.

Notification display counts in run detail and TopBar summaries are `notificationAttentionCount` / `attentionCount` values. They count events needing user attention; they are not unread counts unless a real notification read-state API is introduced.

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/workspace` | Schema-hidden authenticated router registration check. |
| `GET` | `/api/v1/workspace/flows/{flow_id}/runs` | List runs for an owned flow using the real owned `flow_id`. |
| `GET` | `/api/v1/workspace/flows/{flow_id}/sessions` | List sessions for an owned flow by adapting existing run and message records. |
| `GET` | `/api/v1/workspace/shared/flows/{source_flow_id}/sessions` | List sessions for a public shared source flow in the caller's server-derived virtual namespace. The returned items follow the conversation session shape: `id`, `title`, `hasMessages`, `runId`, `status`, `agentName`, `updatedAt`, `timeLabel`, and `isDefault`; the default shared `id` is the server-derived virtual flow id. |
| `GET` | `/api/v1/workspace/shared/flows/{source_flow_id}/usage/window` | Return current-user rolling-window usage for a public shared source flow in the caller's server-derived virtual namespace. |
| `GET` | `/api/v1/workspace/usage/window` | Return current-user rolling-window Agent Workspace usage, optionally filtered by `flow_id`. |
| `PATCH` | `/api/v1/workspace/flows/{flow_id}/sessions/{session_id}` | Rename a session display title for an owned flow without changing the stable session id. |
| `PATCH` | `/api/v1/workspace/shared/flows/{source_flow_id}/sessions/{session_id}` | Rename a session display title for a public shared source flow in the caller's virtual namespace. |
| `PATCH` | `/api/v1/messages/session/{session_id}` and `/api/v1/messages/shared/session/{session_id}` | Playground compatibility rename endpoints update message `session_metadata.display_title` only and preserve stable `session_id`. |
| `DELETE` | `/api/v1/workspace/flows/{flow_id}/sessions/{session_id}` | Delete message-only session state or archive run-backed session state for an owned flow. |
| `DELETE` | `/api/v1/workspace/shared/flows/{source_flow_id}/sessions/{session_id}` | Delete message-only session state or archive run-backed session state for a public shared source flow in the caller's virtual namespace. |
| `POST` | `/api/v1/workspace/flows/{flow_id}/runs` | Create a run for an owned flow using the real owned `flow_id`. |
| `POST` | `/api/v1/workspace/shared/flows/{source_flow_id}/runs` | Create a run for a public shared source flow using `source_flow_id`; the virtual persistence flow id is derived server-side. |
| `POST` | `/api/v1/workspace/runs/{run_id}/branch` | Create a child run from an owner/private source run. Shared/public source runs are not currently branchable through this route. |
| `PATCH` | `/api/v1/workspace/runs/{run_id}` | Update only safe mutable display fields on an accessible owner/private run or current-user persisted shared/public run; shared/public access is verified from persisted run metadata plus the server-derived virtual flow id, never from client-provided virtual/source/user/tenant ids. |
| `POST` | `/api/v1/workspace/runs/{run_id}/cancel` | Soft-cancel an accessible active run by persisting a cancelled/failed state; does not guarantee worker/task termination. |
| `GET` | `/api/v1/workspace/runs/{run_id}` | Return frontend-ready run detail for an accessible owner/private or current-user shared/public run. |
| `GET` | `/api/v1/workspace/runs/{run_id}/topbar` | Return the payload-free run TopBar summary for an accessible owner/private or current-user shared/public run; [details](./agent-workspace-backend-run-topbar.md). |
| `GET` | `/api/v1/workspace/runs/{run_id}/export` | Export an accessible sanitized run as JSON or Markdown. |
| `GET` | `/api/v1/workspace/runs/{run_id}/memory` | Return the sanitized memory ledger for an accessible run. |
| `GET` | `/api/v1/workspace/runs/{run_id}/memory/export` | Export the sanitized memory ledger for an accessible run. |
| `POST` | `/api/v1/workspace/runs/{run_id}/memory/{memory_entry_id}/rollback` | Append a memory rollback ledger entry for an accessible run. |
| `GET` | `/api/v1/workspace/runs/{run_id}/ops` | Return persisted and frontend-mapped ops metrics for an accessible run. |
| `GET` | `/api/v1/workspace/runs/{run_id}/messages` | List messages from an accessible run's reused `MessageTable` session, including sanitized `properties` for conversation-first rendering. |
| `POST` | `/api/v1/workspace/runs/{run_id}/messages` | Persist a user message in an accessible run's reused `MessageTable` session. |
| `POST` | `/api/v1/workspace/runs/{run_id}/messages/stream` | Persist a user message, execute the workspace run through the playground pipeline, and stream conversation SSE envelopes. |
| `GET` | `/api/v1/workspace/runs/{run_id}/approvals` | List approval requests for an accessible run. |
| `POST` | `/api/v1/workspace/approvals/{approval_id}/resolve` | Resolve an approval request. |
| `GET` | `/api/v1/workspace/runs/{run_id}/events` | List redacted persisted workspace events for an accessible run. |
| `GET` | `/api/v1/workspace/runs/{run_id}/trace/summary` | Return compact trace summary data for an accessible run. |
| `GET` | `/api/v1/workspace/runs/{run_id}/trace` | Return sanitized trace detail for an accessible run. |
| `GET` | `/api/v1/workspace/runs/{run_id}/guardrails` | Return guardrail checks, events, and summary for an accessible run. |
| `GET` | `/api/v1/workspace/runs/{run_id}/evidence` | Return sanitized evidence data for an accessible run. |
| `GET` | `/api/v1/workspace/evidence-scopes` | List server-authorized evidence scopes. |
| `POST` | `/api/v1/workspace/runs/{run_id}/attachments` | Store and attach an uploaded file for an accessible run. |
| `GET` | `/api/v1/workspace/runs/{run_id}/stream` | Stream sanitized SSE envelopes for an accessible run. |
| `GET` | `/api/v1/workspace/runs/{run_id}/events/stream` | Alias for the sanitized SSE stream for an accessible run. |

`GET /api/v1/workspace/evidence-scopes` returns `items[]` with `id`, `scope`, `tenantId`, `runCount`, `disabled`, and `disabledReason`. The authoritative field for selecting an evidence scope is the persisted `WorkspaceEvidenceScope.id` UUID. Run-derived scopes that do not have a persisted UUID remain visible for context but are returned with `id: null`, `disabled: true`, and a `disabledReason`; clients must treat them as unavailable/context-only and must not send the textual `scope` value as `evidenceScopeId`. Shared run creation must still omit `evidenceScopeId`; only run message endpoints such as `/runs/{run_id}/messages/stream` may receive a validated UUID evidence scope id.


## Workspace stream startup, build, and diagnostics contract

`POST /api/v1/workspace/runs/{run_id}/messages/stream` has a strict startup order:

1. Persist the user message and transition the run to `RUNNING`.
2. Run workspace preflight over the saved execution flow.
3. Start the build job and record `workspace.build.started`.
4. Only after preflight succeeds and build startup has begun may the endpoint yield the first SSE envelope to the client.

Preflight and build-start therefore happen before the first SSE yield. If preflight fails, no build starts and the stream returns the safe failure sequence instead of a partial build stream. The client should still tolerate network buffering, but backend code must not emit user-visible stream chunks before it knows whether the flow can be built.

`workspace.build.started` is the canonical event that a Workspace run passed preflight and entered build execution. It should include safe identifiers such as `runId`, `sessionId`, `sourceFlowId`, and the backend build/job UUID when available. It must not include raw prompts, SQL, tool payloads, credentials, tokens, secrets, API keys, or reasoning content.

Workspace enforces an active-run guard before creating or streaming another prompt for the same selected run/session. A run already in `PENDING`, `RUNNING`, or `BLOCKED` is considered active. The guard prevents duplicate build jobs and duplicate assistant output for the same run; callers should wait for completion/failure, cancel the active run, or create a new run before submitting again.

The no-visible-assistant-output guard is separate from cancellation and preflight. A run is successful only after a non-empty visible assistant `message.delta` or visible assistant `message.created` is observed. Hidden assistant artifacts, empty assistant messages, build metadata, trace events, tool events, and `message.completed` alone do not count as visible output. If the build exits without visible assistant output, the run fails with `reason="no_visible_assistant_response"`.

The build stream has two watchdog windows:

- **First-event timeout:** after `workspace.build.started`, the runtime waits for the first build-queue event. If no event arrives before the configured first-event timeout, the run fails with a safe build-timeout diagnostic instead of hanging indefinitely.
- **Idle timeout:** after the first build event, the runtime uses build-queue activity as the heartbeat. Long-running builds may remain quiet between SSE-visible envelopes, but they must still produce queue activity before the idle timeout. If the queue is idle beyond that timeout, the run fails with a safe idle-timeout diagnostic.

Flow output mapping is intentionally conservative. `end_vertex` identifies the terminal graph vertex whose output should become assistant-visible content, while `build_data` carries the sanitized build result payload. The runtime maps `end_vertex` to `build_data` only when the vertex exists in the saved graph and the mapped output is a safe, user-visible assistant message or text value. It must not promote arbitrary component internals, hidden outputs, tool input/output payloads, raw SQL, prompts, binary/file payloads, secrets, credentials, tokens, API keys, or reasoning traces into the conversation. If mapping fails or maps only to hidden/empty content, the no-visible-assistant-output guard fails the run rather than fabricating an answer.

### Evidence freshness is server-derived

The Evidence inspector labels its freshness panel "Server-provided freshness for each source", so the server is responsible for supplying it. No component passes `freshness` today — `emit_evidence_source(...)` accepts `confidence` and `freshness`, but neither the SQL nor the Knowledge Base emitter sets them — so `get_run_evidence` derives freshness rather than leaving the panel empty.

Derivation happens at **response** time, not write time. An evidence row is written the moment a component reads its source, so `WorkspaceEvidenceSource.created_at` is the as-of time of the data behind the answer. Computing relative to *now* means a run reopened a week later correctly reports as stale, and no stored value ever needs backfilling. The stored `freshness` column stays untouched.

`_derive_evidence_freshness_display(created_at)` returns `(label, score, status)`:

- **label** reuses `_format_time_label`, the same compact format the rest of the workspace shows (`now`, `5m`, `3h`, `2d`).
- **score** is the 0-100 scale the inspector's freshness bar expects, decaying linearly to zero across `_EVIDENCE_FRESHNESS_STALE_AFTER_SECONDS`.
- **status** is `fresh` within the hour, `aging` within the day, `stale` beyond it. `stale` is deliberately one of the values `STALE_FRESHNESS_STATUSES` in `inspectorTabDots.ts` matches, which is what makes the Evidence stale warning dot reachable — before this it could never fire.

Precedence and placement:

- A component-supplied `freshness` always wins; derivation only fills the gap. Same for `freshnessScore` / `freshnessStatus`, which are merged into source metadata with `setdefault`.
- `freshnessscore` and `freshnessstatus` are in `_SAFE_EVIDENCE_METADATA_KEYS` and `_CANONICAL_RUNTIME_METADATA_KEYS`, so a component that does supply them survives sanitization and reaches the client in the exact camelCase the inspector reads.
- Run-level `freshness` summarizes with the **oldest** source, so a run is never reported as fresher than the stalest evidence behind it. Run-level status lands on `summary.freshnessStatus`, which is where the inspector reads it.
- A run with no evidence sources derives nothing: `freshness` stays `null` and `summary` stays `{}`.

`confidence` is intentionally **not** derived. Unlike freshness it has no measurable definition for a deterministic source read, and nothing consumes it beyond rendering a percentage — the Evidence warning dot rules in `inspectorTabDots.ts` key only on empty sources and freshness status, with no confidence threshold anywhere. It stays `null` until the semantics are defined.

Tests: `test_get_run_evidence_derives_freshness_when_component_supplies_none` and `test_get_run_evidence_preserves_component_supplied_freshness` in `src/backend/base/langflow/tests/services/workspace/test_service.py`. Assertions about *recorded* evidence metadata should filter the derived keys (`_recorded_evidence_metadata`) so they stay strict about sanitization without pinning time-dependent values.

### Terminal build events: `end` is graph-scoped, `build_end` is component-scoped

Only the graph-level `end` event terminates the workspace build stream. `end` is emitted once per graph build by `langflow/api/build.py` (`event_manager.on_end(...)`) when the whole build finishes.

`build_end` is **not** a graph terminal event. Its only emitters in the codebase are the two `finally:` blocks of the component-as-tool wrapper in `lfx/base/tools/component_tool.py`, which bracket every tool invocation with `on_build_start` / `on_build_end` and carry `{"id": <component id>}`. A single graph build therefore emits one `build_end` per component-as-tool call, all of them well before the build ends.

The workspace stream reducer must key its terminal handling and `build_end_seen` state on `end` alone. Both of these live in `langflow/services/workspace/service.py`: the build-event dispatch in `_workspace_envelopes_from_build_queue`, and `_update_build_stream_state_for_envelope`.

Regression this guards against: while `build_end` was treated as terminal, the stream broke out of its consume loop and finalized the run the instant an agent called its first tool. The agent's tokens, its non-empty assistant `add_message`, and the remaining `end_vertex` events all arrived after the consumer had stopped, so the no-visible-assistant-output guard fired and marked the run `FAILED` with `reason="no_visible_assistant_response"` — even though the backing graph job went on to complete successfully and persist the full assistant answer. Read paths (`/messages`, `/evidence`) still returned the answer, so the run looked failed and empty live but correct after a reload. This affected **every** tool-calling agent flow; tool-free flows never emit `build_end` and were unaffected.

Covered by `test_stream_workspace_run_message_component_tool_build_end_does_not_terminate_stream` in `src/backend/tests/unit/api/v1/test_workspace.py`. Test fixtures that need to terminate a workspace stream must enqueue `{"event": "end"}`, not `{"event": "build_end"}`.

Diagnostics and support tooling must use the canonical persisted run UUID from `WorkspaceRun.id` and workspace API routes. `RUN-*` values are display labels only; they are not stable lookup keys, authorization keys, or diagnostics identifiers.

## Rolling-window user usage summary

Agent Workspace exposes read-only rolling-window usage endpoints for the TopBar usage pills:

```http
GET /api/v1/workspace/shared/flows/{source_flow_id}/usage/window?window_hours=24
GET /api/v1/workspace/usage/window?window_hours=24
```

`window_hours` is optional, defaults to `24`, and accepts integer values from `1` through `168`. `/api/v1/workspace/usage/window` also accepts optional `flow_id`. The server computes the window in UTC from `now_utc - window_hours` to `now_utc`.

The response shape is:

```json
{
  "windowStart": "...",
  "windowEnd": "...",
  "windowHours": 24,
  "totalTokens": 40000,
  "agentWorkingTimeMs": 23400000,
  "runCount": 3,
  "activeRunCount": 1,
  "scope": "shared_flow",
  "sourceFlowId": "...",
  "flowId": "...",
  "computedAt": "..."
}
```

These totals are current-user rolling-window aggregates, not selected-session metrics. Archived `WorkspaceRun` records are excluded from the rolling 24-hour usage summary, and runs marked as archived by safe metadata do not contribute to `runCount`, `activeRunCount`, `totalTokens`, or `agentWorkingTimeMs`. Tokens are calculated per run by priority: trace/span leaf token usage, latest `WorkspaceOpsMetric` token metric, then assistant `MessageTable.properties.usage` fallback. Leaf-span detection is based on all spans in the trace, while token inclusion is still bounded by the rolling window using each leaf span's effective timestamp. This avoids counting aggregate parent spans when child spans exist outside the current window. When an assistant message is explicitly marked as aggregate usage, such as `usage_includes_tool_usage` / Agent Steps, the service compares that aggregate message usage with the trace/span leaf total and uses the larger value, so aggregate message usage can replace rather than merely fall back after trace/span tokens. Agent working time is calculated per run from merged trace/span intervals, with a run started/completed/failed interval fallback only when the run has no span data; traced runs with span rows outside the rolling window do not fall back to the run interval. Nested or overlapping spans inside one run are merged, while concurrent runs are summed as Agent capacity time. Active runs use current server time as their temporary end time until completion or failure.

The implementation uses existing `WorkspaceRun`, `WorkspaceOpsMetric`, `TraceTable`, `SpanTable`, and `MessageTable` data only. It adds no new database table, no new cache table, no new SQLModel column, no new index, and no Alembic migration. Query cost depends on existing run/span/message volume within the rolling window, and final token counts for still-running spans may not appear until provider usage data is persisted. The shared route uses the current user's virtual flow namespace and requires real authenticated identity, preserving the existing shared workspace AUTO_LOGIN/unauthenticated persistence boundary.

## Run TopBar summary

`GET /api/v1/workspace/runs/{run_id}/topbar` is the current backend contract for the Agent Workspace bell count. There is intentionally no separate `notifications-summary`, `notification-summary`, or unread-notifications endpoint for the always-visible TopBar. Clients that need notification counts for that TopBar bell must read the embedded `notificationSummary.warningCount`, `notificationSummary.errorCount`, and `notificationSummary.attentionCount` fields from the TopBar response. A standalone notifications summary API is optional and should be added only if a dedicated bell list or drawer needs its own data contract.

TopBar notification counts are attention counts derived from persisted workspace run event levels; they are not unread/read-state counts. `notificationSummary.attentionCount` counts normalized `warning`, `error`, and `attention` event levels, while `display.notificationAttentionCount` mirrors the same value for display consumers. Any legacy `display.unreadNotificationsCount` value is only a backward-compatible alias for the attention count and must not be interpreted as unread state.

See [Backend API - Get Workspace Run TopBar Summary](./agent-workspace-backend-run-topbar.md) for the full payload contract.

## Backend API - Get Workspace Run Notifications Summary

Agent Workspace does not currently expose a standalone backend API for workspace run notifications summary. The always-visible TopBar bell reads the embedded `notificationSummary` from `GET /api/v1/workspace/runs/{run_id}/topbar`; a separate summary endpoint is optional and only needed for a dedicated bell list or drawer.

Use the embedded fields as follows:

- `notificationSummary.warningCount`: count of events whose normalized payload `level` is `warning`.
- `notificationSummary.errorCount`: count of events whose normalized payload `level` is `error`.
- `notificationSummary.attentionCount`: count of events whose normalized payload `level` is `warning`, `error`, or `attention`.

These values represent notifications that need attention, not notifications that are unread. Clients must not implement read/unread UI semantics from this contract. The current TopBar bell must not call or expect a separate notifications-summary endpoint; a future standalone endpoint should be reserved for a dedicated bell list or drawer with its own contract.

## Server-backed RunInspectorPanel diagnostic endpoints

The frontend diagnostic data hooks consume the following run-scoped endpoints under the versioned `/api/v1/workspace` mount. These endpoints are consumed by `AgentWorkspacePage` and rendered through `RunInspectorPanel`; `RunMainPanel` remains conversation-only. Responses serialize with frontend camelCase aliases. Each endpoint requires authentication, verifies that the run is accessible to the current active user, and uses the same non-disclosing not-found behavior for missing or unauthorized runs.

These endpoints back the right-side RunInspectorPanel and related supporting surfaces. They must not be documented or consumed as center RunMainPanel diagnostic tabs; RunMainPanel remains conversation-only.

### `GET /api/v1/workspace/runs/{run_id}/guardrails`

Returns guardrail content for the Guardrails inspector tab.

```ts
type WorkspaceRunGuardrailsResponse = {
  summary: Record<string, unknown>;
  checks: Array<{
    id: string;
    runId?: string;
    name: string;
    status: "pass" | "warn" | "warning" | "failed" | string;
    detail?: string | null;
    createdAt?: string;
  }>;
  events: Array<{
    id: string;
    runId?: string;
    checkId?: string | null;
    status: "pass" | "warning" | "failed" | string;
    message: string;
    createdAt?: string;
    timestamp?: string;
  }>;
};
```

### `GET /api/v1/workspace/runs/{run_id}/evidence`

Returns evidence content for the Evidence inspector tab. `sources` and `evidenceSources` carry the same frontend-ready source row shape so existing and newer panel code can consume either field.

```ts
type WorkspaceRunEvidenceResponse = {
  summary: Record<string, unknown>;
  sources: WorkspaceEvidenceSourceItem[];
  evidenceSources: WorkspaceEvidenceSourceItem[];
  confidence: number | null;
  freshness: string | null;
};

type WorkspaceEvidenceSourceItem = {
  id: string;
  runId?: string;
  name: string | null;
  nameRedacted: boolean;
  sourceType: string;
  confidence: number | null;
  freshness: string | null;
  metadata: Record<string, unknown>;
  createdAt: string;
};
```

### `GET /api/v1/workspace/runs/{run_id}/trace/summary`

Returns compact summary content for the Trace inspector tab.

```ts
type WorkspaceTraceSummaryResponse = {
  timeline: Array<{
    id?: string;
    sequence?: number;
    time?: string;
    timestamp?: string;
    created_at?: string;
    createdAt?: string;
    tone?: "green" | "blue" | "amber" | string;
    title?: string;
    event_type?: string;
    eventType?: string;
    actor?: string;
    detail?: string;
    message?: string;
    summary?: string;
    status?: string;
    level?: string;
    metadata?: Record<string, unknown>;
  }>;
  handoff: Record<string, unknown>;
  replayAvailable: boolean;
};
```

### `GET /api/v1/workspace/runs/{run_id}/trace`

Returns sanitized trace detail for the Trace inspector tab, including enough structure for lanes, segments, raw event count, and retry groups. Raw event objects are sanitized display envelopes; they are not raw tool payloads or hidden reasoning.

```ts
type WorkspaceTraceResponse = {
  traceId: string | null;
  lanes: Array<{
    id: string;
    label: string;
    metadata?: Record<string, unknown>;
  }>;
  segments: Array<{
    id: string;
    laneId?: string;
    left?: number;
    top?: number;
    width?: number;
    height?: number;
    tone?: "green" | "blue" | "orange" | "red" | string;
    metadata?: Record<string, unknown>;
  }>;
  rawEvents: Array<{
    id?: string;
    timestamp?: string;
    time?: string;
    laneId?: string;
    lane?: string;
    level?: "info" | "warning" | "error" | string;
    severity?: string;
    message?: string;
    summary?: string;
    title?: string;
    payload?: Record<string, unknown>;
  }>;
  retryGroups: Array<{
    id: string;
    label?: string;
    reason?: string;
    count?: number;
    events?: WorkspaceTraceResponse["rawEvents"];
    metadata?: Record<string, unknown>;
  }>;
};
```

### `GET /api/v1/workspace/runs/{run_id}/memory`

Returns sanitized memory ledger rows for the Memory inspector tab. Restricted memory values use `value: null` with `redactedValue` populated instead of exposing the stored value.

```ts
type WorkspaceRunMemoryResponse = {
  items: Array<{
    id: string;
    scope: string;
    operation: string;
    key: string;
    value: string | null;
    redactedValue: string | null;
    reason: string | null;
    expiry?: string | null;
    expiresAt?: string | null;
    rollbackAllowed: boolean;
    createdAt: string;
    traceEventId: string | null;
  }>;
};
```

### `GET /api/v1/workspace/runs/{run_id}/ops`

Returns persisted and frontend-mapped operational data for the Ops inspector tab.

```ts
type WorkspaceRunOpsResponse = {
  items: Array<{
    id: string;
    runId?: string;
    name: string;
    value: number;
    unit: string | null;
    status: string | null;
    recordedAt: string;
  }>;
  opsEvalMetrics: Array<{
    id: string;
    name: string;
    score: number;
    threshold: number;
    status: "pass" | "warning" | "failed" | string;
  }>;
  opsSignals: Array<{
    id: string;
    label: string;
    value: string;
    tone?: "default" | "success" | "warning" | null;
  }>;
  latencySamples: Array<{
    timestamp: string;
    p50Ms: number;
    p95Ms: number;
  }>;
  regressionWatch: {
    openCount: number;
    label: string;
    trendPoints: number[];
  };
  computedAt: string | null;
};
```

Empty Ops responses return empty `items`, `opsEvalMetrics`, `opsSignals`, and `latencySamples`; `regressionWatch.openCount` is `0`; and `computedAt` is `null`.

## Flow id authority for owner/private vs shared/public workspaces

Agent Workspace has two route families with different flow-id authority rules:

| Workspace mode | Client URL id | Server storage id | Authority rule |
| --- | --- | --- | --- |
| Owner/private | `flow_id` | The same real owned `flow_id`. | The flow must belong to `current_user.id`; existing owner/private behavior is unchanged. |
| Shared/public | `source_flow_id` | A virtual workspace flow id derived from `current_user.id + source_flow_id`. | The source flow must exist and be public; the derived virtual id is never accepted from the client as authority. |

Shared/public routes intentionally keep the public artifact id visible in the URL and hide the virtual persistence id behind the service boundary. A response may include sanitized metadata such as `source_flow_id` or `virtual_flow_id` for provenance/debug display, but follow-up calls must continue to use `source_flow_id` in `/api/v1/workspace/shared/flows/{source_flow_id}/...` URLs. Clients must not persist the virtual id in local storage, route state, query cache keys, or request bodies as the identity of the workspace.

Anonymous public-flow visitors and AUTO_LOGIN fallback identities are local-only for shared workspace persistence. The server rejects shared list/create/rename/delete persistence when AUTO_LOGIN is enabled and the request does not present an explicit bearer token, access cookie, or API key. The client should keep those visitors on ephemeral local session shells and must not retry against owner/private `/flows/{flow_id}` routes for a public `source_flow_id`.

Foreign/private/non-public access is non-leaking:

- Owner/private routes return the same not-found response when the real `flow_id` is missing or belongs to another user.
- Shared/public routes return the same not-found response when `source_flow_id` is missing, private, foreign-but-private, or otherwise non-public.
- Shared session mutation and run creation first resolve `source_flow_id` to the caller's virtual namespace, so a valid session id in another user's namespace is indistinguishable from an unknown session id.

### Route examples

#### Session list

Owner/private session list uses the real owned flow id:

```http
GET /api/v1/workspace/flows/11111111-1111-1111-1111-111111111111/sessions?limit=20
```

Shared/public session list uses the public source flow id and derives the virtual namespace server-side:

```http
GET /api/v1/workspace/shared/flows/22222222-2222-2222-2222-222222222222/sessions?limit=20
```

#### First-run creation and binding

For an owned/private flow, first-message promotion keeps the existing route and binds the provided local `sessionId` to the newly created run. The `sessionId` remains the stable sidebar identity, and the returned run id is attached as optional run state:

```http
POST /api/v1/workspace/flows/11111111-1111-1111-1111-111111111111/runs
Content-Type: application/json

{
  "sessionId": "local-session-abc",
  "title": "Market research",
  "initialMessage": "Compare Q2 and Q3 demand."
}
```

For a shared/public flow, first-message promotion uses the source flow id in the URL. The server computes the virtual workspace flow id for `current_user.id + source_flow_id`, stores the run under that derived id, records the `source_flow_id` as provenance metadata, and returns a normal `WorkspaceRunSummary` whose `id` is the backend run id the client should bind to the existing local shell while preserving the stable sidebar `sessionId`:

```http
POST /api/v1/workspace/shared/flows/22222222-2222-2222-2222-222222222222/runs
Content-Type: application/json

{
  "sessionId": "local-shared-session-abc",
  "title": "Shared workspace session",
  "initialMessage": "Start shared analysis."
}
```

The client updates the local shell with the returned `runId`/status, changes `isLocalShell` from `true` to `false`, and preserves the same stable `sessionId`. The `runId` is optional until first prompt promotion succeeds. The client continues to treat `source_flow_id` as the route id for shared session list, rename, delete, and first-run creation.

#### Rename

Owner/private rename:

```http
PATCH /api/v1/workspace/flows/11111111-1111-1111-1111-111111111111/sessions/local-session-abc
Content-Type: application/json

{ "title": "Renamed private session" }
```

Shared/public rename:

```http
PATCH /api/v1/workspace/shared/flows/22222222-2222-2222-2222-222222222222/sessions/local-shared-session-abc
Content-Type: application/json

{ "title": "Renamed shared session" }
```

#### Delete

Owner/private delete:

```http
DELETE /api/v1/workspace/flows/11111111-1111-1111-1111-111111111111/sessions/local-session-abc
```

Shared/public delete:

```http
DELETE /api/v1/workspace/shared/flows/22222222-2222-2222-2222-222222222222/sessions/local-shared-session-abc
```

In both modes, deleting a run-backed session archives the caller's run state and deleting a message-only session clears only caller-owned message state. In shared mode, “caller-owned” means the records in the virtual namespace derived from `current_user.id + source_flow_id`.

## Phase 1–3: Run lifecycle, messages, attachments, and streaming

### Run status compatibility

Workspace runs persist and return uppercase frontend-compatible lifecycle enum values:

- `PENDING`
- `RUNNING`
- `BLOCKED`
- `COMPLETED`
- `FAILED`

Workspace stages use the separate uppercase values `DONE`, `ACTIVE`, `PENDING`, and `BLOCKED`.

The run list endpoint accepts exact run-status values case-insensitively and also accepts frontend aliases. Comma-separated values and repeated `status` query parameters are both supported. The mapping is:

| Filter value | Effective statuses |
| --- | --- |
| `active` | `RUNNING` |
| `pending` | `PENDING`, `BLOCKED` |
| `failed` | `FAILED` |
| `all` | No status restriction. |
| Exact enum value such as `running` or `COMPLETED` | The corresponding uppercase enum value. |

Unknown filter values return `422` and list the allowed enum statuses.

### List runs

`GET /api/v1/workspace/flows/{flow_id}/runs`

| Name | Type | Default | Notes |
| --- | --- | --- | --- |
| `q` | string | `null` | Optional title search. |
| `status` | string or repeated string | `null` | Optional exact statuses or compatibility aliases. |
| `limit` | integer | `20` | Must be between `1` and `100`. |
| `cursor` | string | `null` | Cursor returned by a previous response. |

The endpoint lists only runs for an owned flow and returns `items` plus `nextCursor`.

### List sessions

`GET /api/v1/workspace/flows/{flow_id}/sessions`

| Name | Type | Default | Notes |
| --- | --- | --- | --- |
| `q` | string | `null` | Optional case-insensitive search across available session display fields, including title and agent name when present. |
| `status` | string or repeated string | `null` | Optional run status filter for run-backed sessions. Accepts the same exact statuses and compatibility aliases as the run list endpoint. Message-only sessions without a run are returned only when no status filter is applied; the Default Session remains available on the first page for a valid owned flow. |
| `limit` | integer | `20` | Must be between `1` and `100`. |
| `cursor` | string | `null` | Cursor returned by a previous response. |

The endpoint lists sessions for a valid owned flow context and returns `items` plus `nextCursor`. The first page always includes the Default Session entry for a valid owned flow when it matches the optional text query, even when no runs or messages exist and even when a run-status filter is applied. Status filters apply to non-default run-backed sessions; message-only sessions without a run are returned only when no status filter is applied. Session rows are derived by merging session ids from existing `MessageTable.session_id` rows and `WorkspaceRun.session_id` rows for the flow. Foreign-user sessions are excluded; run-backed sessions must belong to runs created by the current user, and message-derived sessions are scoped to the current user's owned flow context.

Frontend grouping is intentionally client-owned. The current Agent Workspace UI places all sessions, including the local Default Session shell, under `TODAY`; there is no backend-required `DEFAULT` group. Local/default shells that do not yet have a backend run use `PENDING` as a UI placeholder status rather than a separate `READY` state, and Default Session is ordered first within `TODAY`.

Run-backed sessions include `runId`, `status`, `title`, `agentName`, `updatedAt`, and `timeLabel` in the response item. Message-only sessions include `hasMessages: true` and do not include `runId`. Shared/public session listing uses the parallel `GET /api/v1/workspace/shared/flows/{source_flow_id}/sessions` route with the same query and response shape, but it resolves records from the server-derived virtual namespace for `current_user.id + source_flow_id` instead of trusting a client-supplied virtual flow id.

This endpoint is an adapter over existing `MessageTable` and `WorkspaceRun` records. It does not introduce a persistent `workspace_session` table or require a database migration yet.

### Rename and delete sessions

`PATCH /api/v1/workspace/flows/{flow_id}/sessions/{session_id}`

`DELETE /api/v1/workspace/flows/{flow_id}/sessions/{session_id}`

Agent Workspace session identifiers are stable storage and routing keys. The `sessionId` value remains stable for the life of a session and must not be renamed, rewritten, or used as the user-facing label. The mutable user-facing display name is `title`.

Rename requests accept a JSON body with `title`. The endpoint updates only the display title and returns the session list item shape for the renamed session. Rename behavior is:

- The Default Session cannot be renamed; requests targeting the default session are rejected.
- Run-backed sessions persist the display title on the primary owned `WorkspaceRun.title` and retain the same `WorkspaceRun.session_id` value.
- Message-only sessions persist the display title in safe `MessageTable.session_metadata` owned by the current user. If a future implementation cannot persist message-only titles safely, it must instead return a documented run-backed-only persistence response without pretending that the message-only rename was durably stored.

Delete requests do not rename or recycle `sessionId` values. Successful deletes return `204 No Content`. Delete behavior is:

- The Default Session remains a synthetic entry in future list responses for a valid owned flow, even after its owned visible state is cleared.
- Message-only sessions delete or clear only messages owned by the current active user for the requested flow and `sessionId`.
- Run-backed sessions are soft-archived by setting `WorkspaceRun.metadata_json["archived"] = true`; the stable `WorkspaceRun.session_id` remains unchanged, and archived sessions are omitted from future session list responses.

Session mutations are non-leaking and scoped to the current active user and flow. Foreign and unknown sessions must be handled indistinguishably so callers cannot infer whether a foreign session exists. Rename attempts for foreign or unknown sessions return the same non-disclosing not-found response; delete attempts are idempotent and do not mutate foreign runs or messages.

### Create a run

`POST /api/v1/workspace/flows/{flow_id}/runs`

The JSON body accepts `title`, `initialMessage`, `sessionId`, `tenantId`, `environment`, and `scope`. The created run starts in `PENDING`.

```ts
type WorkspaceRunCreate = {
  title?: string; // default: "Untitled run", 1..255 chars when provided
  initialMessage?: string | null; // max 10,000 chars; accepted for persistence only, not echoed by this endpoint
  sessionId?: string | null; // optional selected Agent Workspace session id
  tenantId?: string | null; // accepted for shape compatibility but not trusted for persistence
  environment?: string | null; // max 255 chars
  scope?: string | null; // accepted for shape compatibility but not trusted for persistence
};
```

Client context is not authoritative: `tenantId` and `scope` are accepted only for request-shape compatibility and are not trusted from the client. Trusted server-side identity overrides tenant context, and scope is currently constrained to the safe user scope unless trusted service logic allows otherwise.

When `sessionId` is omitted or `null`, creation preserves the previous behavior and gives the run a generated workspace session id. When `sessionId` is provided, the backend validates and sanitizes it, then binds `WorkspaceRun.session_id` to the selected Agent Workspace session.

When `initialMessage` is present, creation persists that text through the existing `MessageTable` write helper for the resolved workspace session. Creation emits redacted workspace events for `session.promoted`, `run.created`, and `message.created` when the initial message is persisted.

### Update a run

`PATCH /api/v1/workspace/runs/{run_id}`

The update schema is `WorkspaceRunUpdate` and accepts only `title`, `scopeLocked`/`scope_locked`, `pinned`, and `metadata`. `metadata` is not a generic raw-metadata write surface: the service copies only safe display flags (`scope_locked`, `scopeLocked`, and `pinned`) into stored run metadata and ignores unrelated metadata keys. Unknown or protected top-level fields are rejected with `422`; the route does not allow arbitrary ownership, tenant, scope, status, timestamps, session, trace, parent, environment, source-flow, virtual-flow, user, or execution-context mutation. Shared/public run access is resolved from persisted run metadata and the server-derived virtual flow id for the current user; client-provided virtual/source/user/tenant identifiers are ignored for authority.

## Rolling-window user usage summary

Agent Workspace exposes read-only rolling-window usage endpoints for the TopBar usage pills:

```http
GET /api/v1/workspace/shared/flows/{source_flow_id}/usage/window?window_hours=24
GET /api/v1/workspace/usage/window?window_hours=24
```

`window_hours` is optional, defaults to `24`, and accepts integer values from `1` through `168`. `/api/v1/workspace/usage/window` also accepts optional `flow_id`. The server computes the window in UTC from `now_utc - window_hours` to `now_utc`.

The response shape is:

```json
{
  "windowStart": "...",
  "windowEnd": "...",
  "windowHours": 24,
  "totalTokens": 40000,
  "agentWorkingTimeMs": 23400000,
  "runCount": 3,
  "activeRunCount": 1,
  "scope": "shared_flow",
  "sourceFlowId": "...",
  "flowId": "...",
  "computedAt": "..."
}
```

These totals are current-user rolling-window aggregates, not selected-session metrics. Archived `WorkspaceRun` records are excluded from the rolling 24-hour usage summary, and runs marked as archived by safe metadata do not contribute to `runCount`, `activeRunCount`, `totalTokens`, or `agentWorkingTimeMs`. Tokens are calculated per run by priority: trace/span leaf token usage, latest `WorkspaceOpsMetric` token metric, then assistant `MessageTable.properties.usage` fallback. Leaf-span detection is based on all spans in the trace, while token inclusion is still bounded by the rolling window using each leaf span's effective timestamp. This avoids counting aggregate parent spans when child spans exist outside the current window. When an assistant message is explicitly marked as aggregate usage, such as `usage_includes_tool_usage` / Agent Steps, the service compares that aggregate message usage with the trace/span leaf total and uses the larger value, so aggregate message usage can replace rather than merely fall back after trace/span tokens. Agent working time is calculated per run from merged trace/span intervals, with a run started/completed/failed interval fallback only when the run has no span data; traced runs with span rows outside the rolling window do not fall back to the run interval. Nested or overlapping spans inside one run are merged, while concurrent runs are summed as Agent capacity time. Active runs use current server time as their temporary end time until completion or failure.

The implementation uses existing `WorkspaceRun`, `WorkspaceOpsMetric`, `TraceTable`, `SpanTable`, and `MessageTable` data only. It adds no new database table, no new cache table, no new SQLModel column, no new index, and no Alembic migration. Query cost depends on existing run/span/message volume within the rolling window, and final token counts for still-running spans may not appear until provider usage data is persisted. The shared route uses the current user's virtual flow namespace and requires real authenticated identity, preserving the existing shared workspace AUTO_LOGIN/unauthenticated persistence boundary.

## Run TopBar summary

`GET /api/v1/workspace/runs/{run_id}/topbar`

The TopBar response is a deliberately narrow, camelCase read contract. It contains the run ID, title, lifecycle status, environment, scope, tenant display value, safe display information, ordered stage summaries, formatted metrics text, pending-approval count, and notification counts. It never includes run metadata, event payloads, messages, memory, evidence, trace data, tool choices, guardrail details, or raw payload fields.

Notification levels use the same normalization as event-list reads: values are converted to strings, trimmed, and lowercased. `warningCount` counts normalized `warning` events, `errorCount` counts normalized `error` events, and `attentionCount` counts all events whose normalized level is `warning`, `error`, or `attention`.

Only pending approvals and grouped event-level counts are aggregated; approval and event rows are not loaded. TopBar metrics are restricted to the latest p95, token, and cost metric families, ordered by `recorded_at DESC, id DESC`, while retaining the documented aliases for each family.

### Run detail

`GET /api/v1/workspace/runs/{run_id}`

The detail response is a frontend-ready aggregate. It includes the run summary and display fields plus persisted stages, tool choices, metrics, events, guardrails, evidence, approvals, memory entries, safe trace summary data, message summary data, and derived frontend sections such as plan, stage summary, memory ledger, ops evaluation metrics, and latency samples.

### Messages and existing `MessageTable` session reuse

`GET /api/v1/workspace/runs/{run_id}/messages`

| Name | Type | Default | Notes |
| --- | --- | --- | --- |
| `order_by` | string | `timestamp` | Only `timestamp` is accepted. |
| `limit` | integer | `50` | Must be between `1` and `100`. |
| `cursor` | string | `null` | Timestamp-and-id cursor returned by a previous response. |

The message list returns `items` and `nextCursor`, ordered by `MessageTable.timestamp` and `MessageTable.id`. It queries the existing message table by both the run's `flow_id` and `session_id`. A run without a session returns an empty list.

`POST /api/v1/workspace/runs/{run_id}/messages`

The send endpoint accepts a user message body with `text`, optional `files`, and optional `evidenceScopeId`. It persists a regular `MessageTable` row rather than creating a workspace-specific message table. If needed, it generates a `workspace-{run_id}` session id and reuses that session for later messages. Workspace-safe session metadata records `workspace_run_id`, the trusted `user_id`, and optional `evidence_scope_id`.

Sending a message appends a redacted `message.created` workspace event. `PENDING` and `BLOCKED` runs transition to `RUNNING`. Completed and failed runs return `409` unless a configured continuation adapter explicitly allows a terminal continuation.


## Workspace Conversation Streaming

`POST /api/v1/workspace/runs/{run_id}/messages/stream`

The conversation streaming endpoint is the execution path used by Agent Workspace prompts after a workspace run exists. It accepts the same `WorkspaceRunMessageCreate` body as the non-streaming message endpoint and returns `text/event-stream`:

```ts
type WorkspaceRunMessageCreate = {
  text: string; // trimmed, 1-10_000 characters
  files?: string[];
  evidenceScopeId?: string | null;
  agentName?: string | null;
  sessionDisplayTitleGeneration?: {
    enabled: boolean;
    provider?: string | null;
    name?: string | null;
  } | null;
};
```


### AI session title generation

The optional Agent Workspace AI session rename feature is carried on the message body as `sessionDisplayTitleGeneration` (backend field `session_display_title_generation`). The schema remains strict: this explicit field is accepted, while unknown payload keys continue to be rejected. The public session/run API field remains `title`; no `display_name` or `displayName` API field is introduced. Existing display metadata continues to use `display_title` / `displayTitle`.

When enabled with a valid available language model, the backend attempts title generation only for the first persisted user message in the run/session. This attempt is best-effort and must never block, fail, or roll back the main prompt send when the feature is disabled, no model is selected, the model is unavailable, model loading is stale, generation is slow, or generation fails. Title generation uses a normal LLM model selection and does not require the Agent component's `tool_calling=True` behavior.

A successful generated title updates `WorkspaceRun.title` and `WorkspaceRun.metadata_json.display_title`, then emits the existing `session.renamed` stream event so sidebar, main header, and inspector consumers can reuse the same reducer path as manual rename. The run metadata records AI provenance with `display_title_source: "ai"`, `display_title_model: { provider, name }`, `display_title_generated_at`, `display_title_generation_attempted_at`, and `display_title_generation_message_id`. Manual rename remains authoritative: when a session has been manually renamed, AI generation must not overwrite that title. Default Session promotion keeps the same stable session identity/session id; after promotion to a persisted backend run, the generated title may rename its display title only.

Requirement source: Confluence page "Agent Workspace AI Session Title Generation Requirement" (https://diagonalmatrix.atlassian.net/wiki/spaces/~607b3988852e71006cc090a3/pages/348454915/Agent+Workspace+AI+Session+Title+Generation+Requirement).

The endpoint first verifies generic run access, ensures the run has a stable `session_id` (creating `workspace-{run_id}` when needed), persists the user's prompt as a normal `MessageTable` row in the workspace run namespace, moves the run to `RUNNING`, writes the matching workspace events, and then starts the flow build through the playground pipeline with `InputValueRequest(input_value=text, session=run.session_id, type="chat")`. Shared/public runs execute the public source flow but persist messages back into the server-derived virtual workspace flow namespace.

### Stream envelope format

Each SSE frame is emitted with a canonical event name and a JSON data envelope. Clients should accept either named SSE frames (`event: message.delta`) or default `message` frames whose JSON body carries `event`, `type`, or `eventType`.

```ts
type WorkspaceConversationStreamEnvelope = {
  event: string;
  runId?: string; // serialized from backend run_id
  run_id?: string;
  timestamp: string;
  payload: Record<string, unknown>;
};
```

Canonical conversation stream events are:

| Event | Payload shape | Effect |
| --- | --- | --- |
| `run.status.updated` | Redacted workspace event envelope whose payload includes `previous_status` / `previousStatus` and `status` when available. | Keeps run/sidebar status in sync while the prompt is executing. The stream sends an initial transition to `RUNNING` and later `COMPLETED` or `FAILED` events. |
| `message.created` | A complete `WorkspaceRunMessageRead` serialized with camelCase aliases, or a redacted build-message payload when the build event cannot be matched to a persisted message row. | Appends or replaces a complete persisted user, assistant, or tool message in the conversation cache. |
| `message.delta` | `{ delta: string, message_id: string }` with compatible aliases accepted by the frontend (`messageId`, `id`, `chunk`, `token`, or `text`). | Appends token text to a client-only partial assistant message until the complete persisted assistant message arrives. |
| `message.completed` | A complete persisted `WorkspaceRunMessageRead` for the assistant message. | Replaces the client-only partial assistant message with the authoritative persisted message row. |
| `message.removed` | Redacted build removal payload. | Reserved for build events that remove a transient message; clients should treat it as stream-only state unless a later message list refetch confirms persisted deletion. |
| `workspace.error` | Redacted error payload, typically `{ error: string | object }`. | Displays a client-only assistant error message and is followed by a failed run status event when the backend marks the run failed. |

`WorkspaceRunMessageRead` entries contain the persisted transcript fields the UI renders:

```ts
type WorkspaceRunMessageRead = {
  id: string;
  flowId: string | null;
  sessionId: string;
  timestamp: string;
  actor: "user" | "assistant" | "tool" | string | null;
  sender: string;
  senderName: string;
  text: string;
  files: string[];
  error: boolean;
  edit: boolean;
  category: string;
  contentBlocks: Array<Record<string, unknown>>;
  sessionMetadata: Record<string, unknown> | null;
};
```

### Persistence model

User messages are persisted before execution starts. The backend builds a normal `MessageTable` row with the trusted current user, the run's `flow_id`, the run's `session_id`, the submitted text/files, optional evidence scope, optional agent name, and workspace-safe session metadata containing `workspace_run_id`, `user_id`, and optional `evidence_scope_id`. It also writes a redacted `message.created` `WorkspaceRunEvent` whose payload records safe identifiers and counts instead of raw prompt text.

`POST /api/v1/workspace/runs/{run_id}/messages/stream` is the only authoritative persistence path for Agent Workspace user prompts. Some playground/runtime graphs may still echo the same `ChatInput` prompt as an `add_message` event or persist an unstamped runtime input row. The workspace stream must not expose that echo as a second `message.created`, must not stamp it into a second workspace user message, and must hide or remove unstamped duplicate rows from the same run `flow_id`/`session_id` before message-list responses are mapped. The retained user prompt row is the one with trusted `sessionMetadata.workspace_run_id`, `user_id`, and optional `agent_name`/`evidence_scope_id`.

Assistant and tool messages are persisted by the playground/build pipeline. When the stream receives an `add_message` build event, the service attempts to resolve the referenced `MessageTable` row by id or by recent message attributes. For shared/public runs, messages created against the public source flow are moved into the workspace persistence namespace by rewriting the message `flow_id` to the virtual workspace flow id, setting the run `session_id`, and stamping `workspace_run_id` in session metadata. The stream then emits `message.created`, and for completed assistant messages also emits `message.completed`.

During this workspace-only stream path, the backend installs the lfx workspace observation context after the trusted user message row is persisted and before the flow build starts. Runtime components can then emit sanitized guardrail decisions or evidence-source references for the current `run_id`, `session_id`, message id, source flow id, and user id. The backend recorder writes those observations through fresh server-side sessions into the existing guardrail/evidence tables and redacted run events. Recorder failures are logged and do not fail the user response, and the context is cleared when execution completes, fails, or is cancelled. Non-workspace and non-workspace-playground executions do not install this context.

### Token deltas and partial messages

Token events are not persisted as separate database rows. The backend maps build `token` events to `message.delta` frames containing the token text and the best available message id. The frontend reducer turns those deltas into a temporary `WorkspaceRunMessageRead`-compatible assistant entry with `streaming: true` and `clientOnly: true`; subsequent deltas with the same message id append to that entry's `text`. When `message.completed` arrives with the persisted assistant `WorkspaceRunMessageRead`, the reducer replaces the client-only partial entry by id. After stream success, the messages query is invalidated so `GET /api/v1/workspace/runs/{run_id}/messages` remains the authoritative transcript.

### First-prompt local-shell promotion

A local shell has a stable sidebar `sessionId` but no backend `run_id`, so it cannot call `POST /api/v1/workspace/runs/{run_id}/messages/stream` directly. The page first promotes the shell with `POST /api/v1/workspace/shared/flows/{source_flow_id}/runs` using only `sourceFlowId`, `sessionId`, `title`, and an abort `signal`. It intentionally does **not** pass `initialMessage`, `files`, `evidenceScopeId`, or `agentName` to create-run. After create-run returns the real `run_id`, the original prompt is sent once through `POST /api/v1/workspace/runs/{run_id}/messages/stream`.

This two-step promotion prevents duplicate prompt persistence. If `initialMessage` were also sent to create-run, the backend create-run path would persist a user message before the streaming endpoint persisted the same prompt again. Keeping prompt text out of create-run makes the streaming endpoint the single owner of first-prompt message persistence and assistant execution.

### Known limitations

- The stream is tied to the request/response lifecycle for the prompt execution; the separate run event streams (`/stream` and `/events/stream`) still emit existing persisted event snapshots and are not a long-lived live-tail subscription to future event inserts.
- Terminal-run continuation is adapter-gated. The default continuation adapter refuses completed/failed-run continuation for the non-streaming send endpoint, and production continuation behavior requires a tested adapter before the UI should promise it.
- `message.delta` frames are transient UI state. Token chunks are not independently persisted; only complete `MessageTable` messages from the build pipeline become authoritative transcript rows.
- Build-event matching is adapter/pipeline-dependent. If an `add_message` event cannot be matched to a persisted `MessageTable` row, the stream emits a redacted payload instead of a complete `WorkspaceRunMessageRead`; the messages refetch remains the source of truth.

### Attachments and existing file storage

`POST /api/v1/workspace/runs/{run_id}/attachments`

The multipart form accepts:

| Name | Type | Required | Notes |
| --- | --- | --- | --- |
| `file` | upload | yes | Stored file bytes. |
| `purpose` | string | no | Optional metadata, maximum 255 characters. |
| `evidence_scope_id` | UUID | no | Optional metadata link. |

The service enforces the existing `max_file_size_upload` setting both before and after reading the upload. It reuses Langflow's existing storage service through `WorkspaceAttachmentStorageAdapter`; it does not introduce a separate attachment blob store. The adapter strips path components from the original filename, stores the bytes under the owning flow with a name shaped like `workspace-run-{run_id}-{timestamp}_{safe_filename}`, and persists a `WorkspaceRunAttachment` metadata row with the stable flow-scoped URI. The response intentionally exposes only safe metadata: attachment id, filename, MIME type, byte size, and creation time.

### SSE streams and payload redaction

`GET /api/v1/workspace/runs/{run_id}/stream`

`GET /api/v1/workspace/runs/{run_id}/events/stream`

Both paths call the same generic accessible-run SSE implementation. The response disables proxy buffering and caching, emits an initial `run.created` snapshot, then emits persisted `WorkspaceRunEvent` rows in sequence order. Known event names and aliases are normalized to frontend event names; unknown persisted events are exposed as safe `trace.event.created` envelopes with their original event type retained as metadata.

Before serialization, SSE envelopes are recursively redacted. Values under sensitive keys are replaced with `[REDACTED]`; this includes keys related to secrets, credentials, tokens, API keys, passwords, private or hidden prompts, reasoning, and raw tool inputs, outputs, or payloads. Run metadata is also passed through the public-metadata sanitizer before serialization.

### Provisional behavior TODOs

- **TODO — remove or redefine the registration check.** `GET /api/v1/workspace` is schema-hidden and currently returns `{ "status": "ok" }` after active-user authentication. It remains an import/registration health check even though business endpoints now exist. The targeted workspace API suite passed, but it does not currently include a dedicated assertion for this schema-hidden route.
- **TODO — connect SSE to live event publication if live tailing is required.** The two SSE paths are implemented and tested for routing, ownership checks, initial snapshots, persisted-event normalization, and recursive sensitive-payload redaction. The current generator emits the existing persisted event snapshot and then completes; it is not yet a long-lived subscription to future event inserts.
- **TODO — wire a production continuation adapter if terminal-run continuation is required.** Message persistence and resumable `PENDING`/`BLOCKED` transitions are implemented. The default adapter intentionally refuses terminal continuation, and the response reports `executionContinued: false` because actual execution resumption is not performed by this service.

## Phase 4: Trace, events, guardrails, and evidence

All Agent Workspace backend APIs are mounted under `/api/v1/workspace` and require the current active user. Run-scoped APIs verify the workspace run through the owning flow and the run creator before returning data, so foreign runs are reported as `404 Run not found` without disclosing whether the run exists.

### Events

`GET /api/v1/workspace/runs/{run_id}/events`

Query parameters:

| Name | Type | Default | Notes |
| --- | --- | --- | --- |
| `level` | string | `null` | Optional comma-separated or repeated filter. Matched against the normalized event payload `level`. |
| `type` | string | `null` | Optional comma-separated or repeated event type filter. The frontend hook parameter is named `eventType`, but it is serialized on the wire as backend query parameter `type`. |
| `event_type` | string | `null` | Legacy-compatible spelling for the same event type filter where supported by deployed backends. Prefer `type` for new frontend calls. |
| `limit` | integer | `100` | Must be between `1` and `100`. |
| `cursor` | string | `null` | Cursor returned by a previous response. |

The endpoint response is compatibility-normalized by frontend consumers: clients must accept either `events` or `items` as the event array field, plus `nextCursor` when pagination continues. Current backend responses may expose `items`; newer or adapter-backed responses may expose `events`. Events are ordered by `createdAt`, `sequence`, and `id`. Event payloads are recursively redacted before serialization; sensitive keys such as tokens, credentials, private prompts, hidden reasoning, and raw tool payloads are replaced with `[REDACTED]`.

Repository-level Raw events source priority is: prefer this events endpoint, fall back to trace detail `rawEvents`, and finally fall back to run detail `traceEvents` only when the higher-priority sources are unavailable or empty. All three sources remain sanitized display envelopes and must not be treated as raw hidden prompts, credentials, reasoning, or tool payload dumps.

### Trace

`GET /api/v1/workspace/runs/{run_id}/trace`

The trace endpoint verifies run ownership, then maps the run's `trace_id` to existing monitor trace/span rows when available. The response contains:

- `traceId`
- `lanes`
- `segments`
- `rawEvents`
- `retryGroups`

If a run has no trace, or if its referenced trace row is unavailable for the run's flow, the endpoint returns the same response shape with empty arrays. Trace lanes and segments intentionally omit raw span inputs, outputs, prompts, and tool payloads. Only allowlisted retry and status metadata is exposed.

### Trace summary

`GET /api/v1/workspace/runs/{run_id}/trace/summary`

The trace summary endpoint returns compact inspector-ready data:

- `timeline`: payload-free event summaries derived from workspace run events. Timeline rows may use either frontend display aliases (`time`, `title`, `detail`) or backend event fields (`timestamp`, `createdAt`/`created_at`, `eventType`/`event_type`, `actor`, `message`, `summary`, `status`, `level`, `sequence`). The UI resolves display time from `time`, `timestamp`, `createdAt`, then `created_at`; display title from `title`, `eventType`, `event_type`, then `actor`; and display detail from `detail`, `message`, `summary`, then `status`. `level: "error" | "warning"` renders amber, `status: "success" | "completed"` renders green, and other rows render blue unless an explicit supported `tone` is supplied.
- `handoff`: the last actor handoff when it can be safely derived.
- `replayAvailable`: `true` only when the run references an existing trace row for the same flow.

This endpoint never returns raw event payloads.

### Guardrails

`GET /api/v1/workspace/runs/{run_id}/guardrails`

The guardrails endpoint returns:

- `checks`: persisted guardrail checks for the run.
- `events`: persisted guardrail events for the run.
- `summary`: `{ passed, total, status }` where `status` is `passed`, `warning`, or `failed`.

Guardrail reads use the same run ownership verification as the rest of the run-scoped workspace APIs.

These endpoints back the right-side RunInspectorPanel and related supporting surfaces. They must not be documented or consumed as center RunMainPanel diagnostic tabs; RunMainPanel remains conversation-only.

### Evidence

`GET /api/v1/workspace/runs/{run_id}/evidence`

The evidence endpoint returns:

- `summary`: run metadata evidence summary.
- `evidenceSources`: safe source records.
- `sources`: compatibility alias for `evidenceSources`.
- `confidence`: the highest available confidence value for the run.
- `freshness`: the first available freshness value for the run.

Evidence source names are visible only when server-side evidence visibility rules allow them. Restricted, private, confidential, or otherwise non-public source names are returned as `[REDACTED]` with `nameRedacted: true`. Metadata is allowlisted to provenance fields such as document IDs, chunk IDs, page/section references, URL/domain, score, freshness, and confidence.

Empty evidence states return empty arrays, not `null`.

### Evidence scopes

`GET /api/v1/workspace/evidence-scopes`

Query parameters:

| Name | Type | Default | Notes |
| --- | --- | --- | --- |
| `flow_id` | UUID | `null` | Optional owned-flow filter. |
| `tenant_id` | string | `null` | Optional tenant filter. The server validates this against the current user's trusted tenant state before applying it. |

The evidence scopes endpoint returns scopes available to the current user across owned flows, or for a single owned flow when `flow_id` is provided. Client-provided `tenant_id` values never expand access; they only narrow results after server-side validation. Shared scopes (`user_id = null`) and current-user scopes are included, while foreign-user scopes and denied tenants are excluded. Development and test fixtures should seed at least one persisted `WorkspaceEvidenceScope` row with a UUID `id` for the relevant flow so the selector remains usable; run-derived rows without that persisted id are context-only and disabled.

### Verification

Phase 4 backend coverage includes tests for:

- redacted run events;
- event `event_type` and `level` filters;
- trace `404` behavior for foreign runs;
- empty trace structures;
- compact trace timelines;
- guardrail `passed`, `warning`, and `failed` summaries;
- restricted evidence source names;
- empty evidence arrays;
- current-user and tenant-filtered evidence scopes;
- access enforcement for all run-scoped endpoints.

## Phase 5: Approvals, branch, and export

Phase 5 keeps the Agent Workspace API under `/api/v1/workspace`. Generic run-scoped runtime endpoints verify either owner/private real-flow access or current-user shared/public virtual-flow access before returning or mutating data, and still require the current user to have created the workspace run. Shared/public access is derived server-side from persisted `source_flow_id` / `sourceFlowId` metadata, a public source flow, and `compute_virtual_flow_id(current_user.id, source_flow_id)`; clients must not supply or persist `virtual_flow_id` as authority. Approval resolution additionally joins the approval to its run before applying the same non-leaking access checks, so foreign approvals are reported as `404 Run not found` without disclosing whether the approval exists.

### Approvals

`GET /api/v1/workspace/runs/{run_id}/approvals`

The approvals endpoint returns the approval requests for an accessible workspace run, ordered newest first. The response shape is:

- `items`: approval request records containing:
  - `id`
  - `runId`
  - `title`
  - `description`
  - `status`
  - `recommendedAction`
  - `createdAt`
  - `resolvedAt`
  - `resolvedBy`
  - `resolutionComment`

Empty approval states return `items: []`.

### Resolve approval

`POST /api/v1/workspace/approvals/{approval_id}/resolve`

Request body:

```json
{
  "action": "approve",
  "comment": "Approved for finance leadership channel."
}
```

Allowed `action` values are `approve`, `deny`, and `review`. The server maps them to `APPROVED`, `DENIED`, and `REVIEWED`, persists `resolvedAt`, `resolvedBy`, and `resolutionComment`, and writes an `approval.resolved` `WorkspaceRunEvent` with a redacted audit payload. If the resolved approval is the last pending approval for a `BLOCKED` run, the service unblocks the run by moving it to `RUNNING` and writes a `run.status.updated` event. Already-resolved approvals return `409`.

Invalid actions are rejected by request validation. Foreign approvals, approvals on foreign flows, and approvals attached to runs created by another user all return `404 Run not found`.

### Branch workspace run

`POST /api/v1/workspace/runs/{run_id}/branch`

Request body (`WorkspaceRunBranchCreate`):

```json
{
  "title": "Q3 revenue analysis - branch",
  "from_message_id": null,
  "copy_evidence_scope": true,
  "copy_memory_scope": true,
  "copy_tool_choices": false,
  "initial_message": null
}
```

Schema fields are `title` (default `"Untitled run"`, 1–255 characters), `from_message_id`, `copy_evidence_scope` (default `false`), `copy_memory_scope` (default `false`), `copy_tool_choices` (default `false`), and `initial_message` (optional, maximum 10,000 characters). Camel-case aliases are also accepted by the API (`fromMessageId`, `copyEvidenceScope`, `copyMemoryScope`, `copyToolChoices`, and `initialMessage`). The service verifies owner/private source-run access first and then current-user shared/public virtual-run access, validates that an optional branch boundary message belongs to the source run conversation, and creates a new `WorkspaceRun` with:

- `parentRunId` set to the source run id;
- `flowId`, `tenantId`, `environment`, and `scope` copied from trusted source-run fields server-side;
- `createdBy` set to the current user;
- `status` initialized to `PENDING`;
- shared/public child metadata preserving the server-owned `source_flow_id` provenance from the source run, plus only safe display flags such as `scope_locked` / `scopeLocked` and `pinned`.

Branching does not mutate the source run. Evidence sources, memory entries, and tool choices are copied only when the matching request flag is enabled and the server-side copy policy allows it. Branch creation writes `run.branched` on the source run and `run.branch.created` on the child run. Shared/public child runs must remain accessible through generic `/api/v1/workspace/runs/{run_id}` detail and TopBar endpoints using the returned child run id because verification can re-derive the same virtual namespace from `current_user.id + source_flow_id`. Foreign source runs, cross-user shared runs, malformed shared provenance, and source flows that are no longer public return non-leaking `404 Run not found` responses and do not create a child run. If product policy disables shared/public branching in the future, the frontend must hide or disable Branch instead of calling this endpoint.

### Update workspace run display metadata

`PATCH /api/v1/workspace/runs/{run_id}` safely updates display metadata for both owner/private real-flow runs and current-user shared/public virtual-flow runs. The mutable surface is limited to `title`, `scope_locked` / `scopeLocked`, and `pinned` display flags. The route must not accept client authority for status, real `flow_id`, `created_by`, tenant ownership, `source_flow_id` provenance, or virtual-flow ids. Cross-user shared mutation attempts return the same non-leaking `404 Run not found` response as detail, TopBar, messages, events, cancel, and branch.

### Export workspace run

`GET /api/v1/workspace/runs/{run_id}/export`

Query parameters:

| Name | Type | Default | Notes |
| --- | --- | --- | --- |
| `format` | string | `json` | Allowed values are `json` and `markdown`. Invalid formats return `422`. |
| `include_trace` | boolean | `false` | Includes sanitized trace summary and trace timeline only when the server-side trace export policy allows it. |
| `include_evidence` | boolean | `true` | Includes sanitized evidence summary and source references only when the evidence export policy allows it. |
| `include_memory` | boolean | `false` | Memory is excluded by default and included only when requested and the memory export policy allows it. |
| `include_ops` | boolean | `true` | Includes sanitized ops metrics only when the ops export policy allows it. |

JSON exports return a structured `WorkspaceRunExport` object with `run`, `messages`, `audit`, and any permitted optional sections: `trace`, `evidence`, `memory`, and `opsMetrics` (schema field `ops_metrics`). Markdown exports render the same redacted export data as a downloadable `text/markdown` response.

Exports compose existing workspace adapters for messages, trace, evidence, metadata sanitization, and event-payload redaction. They do not serialize raw database rows. Sensitive fields such as secrets, credentials, tokens, private prompts, hidden reasoning, and raw tool payloads are redacted or omitted before the response is returned. Every successful export writes a `run.exported` audit event with the selected format and included section list.

### Verification

Phase 5 backend coverage includes tests for:

- approval list access scoped to the current user's run;
- approval approve and deny resolution status updates;
- approval resolution audit events;
- invalid approval action validation;
- foreign approval `404` behavior without existence leaks;
- branch child creation with `parentRunId`;
- source-run immutability during branching;
- branch copy-flag behavior for evidence, memory, and tool choices;
- foreign branch `404` behavior without child creation;
- JSON export expected sections;
- default memory exclusion and permission-gated memory inclusion;
- export permission gating for trace, evidence, and ops sections;
- export audit events;
- recursive redaction of sensitive export values;
- empty export shapes for runs without optional data.

## Phase 6: Memory and Ops

Phase 6 keeps the Agent Workspace API under `/api/v1/workspace`. Run-scoped memory and ops endpoints first verify generic run access, accepting either owner/private real-flow ownership or current-user shared/public virtual namespace ownership, and still require `WorkspaceRun.created_by` to match the current user. Endpoints that also address a memory entry join the entry back to the verified run before mutating it. Foreign resources must not disclose existence: foreign runs, cross-user shared runs, shared runs whose source flow is no longer public, entries attached to another run, entries on an inaccessible flow, and entries owned by another user return `404 Run not found` or an equivalent non-leaking not-found response.

### Run soft cancel

`POST /api/v1/workspace/runs/{run_id}/cancel` provides the backend entry point for the Agent Workspace Stop control on persisted active runs. The operation is intentionally a soft cancel: it persists the run as `FAILED`, sets `failed_at`, stores only safe cancellation metadata (`cancelled`, `cancelled_at`, optional `cancel_reason`, and `cancelled_by`), and appends a `run.failed` event with `payload.cancelled === true` for existing stream compatibility. The endpoint does not claim to terminate an execution worker or background job unless a future implementation wires in a tested task/job cancellation handle.

The cancel route uses the same generic run access verification as other run mutations: owner/private real-flow ownership first, then current-user shared/public virtual namespace verification when run metadata carries `source_flow_id` / `sourceFlowId`. Missing runs, foreign-flow runs, cross-user shared runs, shared runs whose source flow is no longer public, and malformed shared metadata return `404 Run not found`; terminal `COMPLETED` or `FAILED` runs return `409 Conflict`. The response metadata is narrower than raw run metadata and must not expose unrelated metadata, secrets, credentials, prompts, hidden reasoning, or raw tool payloads.

These endpoints back the right-side RunInspectorPanel and related supporting surfaces. They must not be documented or consumed as center RunMainPanel diagnostic tabs; RunMainPanel remains conversation-only.

### Memory ledger

`GET /api/v1/workspace/runs/{run_id}/memory`

The memory ledger endpoint returns append-only memory rows for an accessible workspace run, ordered by creation time and id. The response shape is:

- `items`: memory ledger rows containing:
  - `id`
  - `scope`
  - `operation`
  - `key`
  - `value`
  - `redactedValue`
  - `reason`
  - `expiry`
  - `rollbackAllowed`
  - `createdAt`
  - `traceEventId`

Ownership and scope behavior:

- The run must pass the standard generic run access check before any rows are loaded.
- User and non-tenant scopes are readable for the run owner.
- Tenant-scoped rows require a matching trusted tenant plus an elevated tenant-memory read permission or server-side tenant-memory read flag.
- Scope checks only narrow access after the run is verified; client-provided values never expand memory visibility.

Redaction behavior:

- Restricted memory values are returned with `value: null` and `redactedValue: "[REDACTED]"`.
- A row is restricted when its metadata marks it as sensitive, restricted, private, confidential, or secret; when its scope is restricted/private/sensitive; or when its key is a sensitive key such as a secret, token, credential, private prompt, hidden reasoning, or raw tool payload field.
- Non-restricted values are still sanitized before serialization so raw payload-like structures and sensitive nested values are not emitted.

Empty memory states return `items: []`.

### Roll back memory entry

`POST /api/v1/workspace/runs/{run_id}/memory/{memory_entry_id}/rollback`

Request body:

```json
{
  "reason": "Remove stale account-preference memory before rerun."
}
```

The API requires this request body. The `reason` field is required by the request schema and must be a non-empty string no longer than 10,000 characters; missing bodies or blank reasons return `422`.

Rollback behavior:

- The service verifies generic run access, then verifies that `memory_entry_id` belongs to the verified run.
- The source memory entry must have `rollbackAllowed: true`; otherwise the request returns `400`.
- Tenant-scoped rollbacks require the tenant rollback permission or server-side tenant rollback flag in addition to read access.
- Rollback never edits or deletes the original memory entry. It creates a new append-only ledger record with `operation: "rollback"`, `rolledBack: true`, `memoryEntryId` set to the source entry, `rollbackAllowed: false`, and the supplied `reason`.
- The rollback response is the newly-created ledger row, with the same value redaction rules used by the memory ledger endpoint.

Audit behavior:

- Each successful rollback writes a `memory.rollback.created` `WorkspaceRunEvent` on the run.
- The audit payload records the source memory entry id, rollback entry id, and reason after workspace event redaction.

Foreign runs, cross-user shared runs, shared runs whose source flow is no longer public, entries from another run, entries on an inaccessible flow, or entries attached to a run created by another user return `404 Run not found` or an equivalent non-leaking not-found response.

### Export memory ledger

`GET /api/v1/workspace/runs/{run_id}/memory/export`

Query parameters:

| Name | Type | Default | Notes |
| --- | --- | --- | --- |
| `format` | string | `json` | Only `json` is supported. Unsupported formats return `422`. |

The endpoint exports sanitized memory ledger rows for an accessible workspace run. The response contains:

- `runId`
- `format`
- `memory`: exported memory ledger rows using the same safe ledger shape as the memory read endpoint.

Export permission behavior:

- The run must pass the standard generic run access check.
- Memory export must be explicitly allowed by trusted run metadata, such as `allow_memory_export`, `allowMemoryExport`, `export.allow_memory`, or `export.allowMemory`.
- Tenant-scoped runs and tenant-scoped memory rows require a matching trusted tenant plus the tenant memory export permission or server-side tenant export flag.

Redaction behavior:

- Restricted values are not disclosed in exports. They use the same `value: null` and `redactedValue: "[REDACTED]"` representation as the memory ledger endpoint.
- Exported rows are sanitized before serialization and do not expose raw database rows, raw tool payloads, credentials, tokens, private prompts, or hidden reasoning.

Audit behavior:

- Each successful memory export writes a `memory.exported` `WorkspaceRunEvent` on the run.
- The audit payload includes the requested format, exported entry count, and `sanitized: true`, with event-payload redaction applied.

Foreign runs and foreign memory resources return `404 Run not found` or an equivalent non-leaking not-found response.

### Ops metrics

`GET /api/v1/workspace/runs/{run_id}/ops`

The ops endpoint returns persisted operational metrics for an accessible workspace run. The response shape is:

- `items`: raw safe metric records containing `id`, `runId`, `name`, `value`, `unit`, `status`, and `recordedAt`.
- `opsEvalMetrics`: frontend-ready evaluation metrics containing `id`, `name`, `score`, `threshold`, and `status`.
- `opsSignals`: frontend-ready signals containing `id`, `label`, `value`, and `tone`.
- `latencySamples`: latency samples containing `timestamp`, `p50Ms`, and `p95Ms`.
- `regressionWatch`: regression summary containing `openCount`, `label`, and `trendPoints`.
- `computedAt`: the latest metric `recordedAt` timestamp, or `null` when no metrics exist.

When a run has no metrics, the endpoint returns empty arrays for `items`, `opsEvalMetrics`, `opsSignals`, and `latencySamples`; `regressionWatch.openCount` is `0`; and `computedAt` is `null`.

Metric mapping behavior:

- Evaluation metrics are built from persisted metrics whose sanitized metadata marks them as eval/evaluation metrics or provides a threshold. The persisted `metric.status` is returned directly as the evaluation metric `status`; the service does not infer or overwrite the returned status, so status-driven frontend tone comes from the stored metric status.
- Ops signals are built from metrics whose sanitized metadata marks them as signal/anomaly/loop-signal metrics. The returned signal `tone` comes from sanitized metric metadata and is included only for allowed tones (`default`, `success`, or `warning`).
- Latency samples are built from metrics that provide p50 and p95 latency values by metadata or latency metric names.
- Regression watch is built from persisted regression metrics such as open regression counts and trend points.

Foreign runs return `404 Run not found` or an equivalent non-leaking not-found response.

### Verification

Phase 6 backend coverage includes tests for:

- memory ledger ordering and restricted-value redaction;
- memory ledger empty-state responses;
- tenant-scope read denial without elevated permission and read success for matching elevated tenant identities;
- tenant-scope rollback and export permissions;
- rollback append-only ledger creation without source-entry mutation;
- rollback audit events;
- rollback rejection for entries that are not rollbackable;
- `404` behavior for rollback entries from other runs without existence leaks;
- memory export permission gating;
- memory export restricted-value sanitization and audit events;
- unsupported memory export format validation;
- ops metric mapping for `opsEvalMetrics`, `opsSignals`, `latencySamples`, `regressionWatch`, and `computedAt`;
- empty ops arrays when no metrics exist;
- direct use of persisted `metric.status` for returned evaluation status and status-driven tone.

## Workspace migrations and indexes

Workspace persistence is represented by four Alembic migrations:

1. `b4f2d8c9a1e7_add_workspace_evidence_scope_table.py` adds `workspace_evidence_scope` with per-column indexes for `flow_id`, `scope`, `tenant_id`, and `user_id`, plus composite indexes for `(flow_id, tenant_id, scope)` and `(user_id, tenant_id)`.
2. `c7a8e91f4b2d_add_workspace_approval_resolution_fields.py` adds `resolved_by` and `resolution_comment` to `workspace_approval_request`.
3. `a4f9c2d8e1b3_add_workspace_memory_rollback_fields.py` adds memory-ledger rollback fields and indexes for `(run_id, operation, created_at)` and `rolled_back_entry_id`.
4. `e7c4b1a9d2f6_add_workspace_tables.py` creates any missing core workspace tables and indexes idempotently. This consolidation migration defines `workspace_run`, `workspace_run_event`, `workspace_run_stage`, `workspace_tool_choice`, `workspace_run_attachment`, `workspace_guardrail_check`, `workspace_guardrail_event`, `workspace_evidence_source`, `workspace_approval_request`, `workspace_memory_entry`, and `workspace_ops_metric`.

Important `workspace_run` lookup indexes cover `flow_id`, `session_id`, `trace_id`, `tenant_id`, `created_by`, `parent_run_id`, `(flow_id, created_at)`, `(tenant_id, created_at)`, `parent_run_id` lookup, `status`, and `(created_by, created_at)`. Related tables have run-id indexes, while status-bearing guardrail, approval, and ops tables also index status. Guardrail events index `check_id`; evidence scopes and memory rollback rows retain the specialized composite indexes described above.

## Developer verification commands

Run the targeted workspace suites from the repository root:

```bash
uv run pytest src/backend/base/langflow/tests/api/v1/test_workspace.py
uv run pytest src/backend/base/langflow/tests/services/workspace/test_service.py
uv run pytest src/backend/base/langflow/tests/services/workspace/test_schemas.py
uv run pytest src/backend/base/langflow/tests/services/database/models/workspace/test_model.py
uv run pytest src/backend/base/langflow/tests/services/database/models/workspace/test_migration.py
```

For a single full workspace backend pass, run:

```bash
uv run pytest src/backend/base/langflow/tests/services/database/models/workspace/test_model.py src/backend/base/langflow/tests/services/database/models/workspace/test_migration.py src/backend/base/langflow/tests/services/workspace/test_schemas.py src/backend/base/langflow/tests/services/workspace/test_service.py src/backend/base/langflow/tests/api/v1/test_workspace.py
```

The combined workspace backend pass currently covers 108 tests across API routing, service behavior, schema contracts, model indexes, and migration coverage.

### Final validation on 2026-06-03

The final session-first validation attempted the focused backend workspace suites from the repository root:

```bash
uv run pytest src/backend/base/langflow/tests/services/workspace src/backend/base/langflow/tests/api/v1/test_workspace.py src/backend/base/langflow/tests/services/database/models/workspace src/backend/tests/unit/api/v1/test_workspace.py src/backend/tests/unit/test_session_endpoint.py src/backend/tests/unit/test_messages.py src/backend/tests/unit/test_messages_endpoints.py src/backend/tests/unit/test_session_metadata.py
```

This command did not reach pytest collection because `uv` could not fetch `semchunk==3.2.5` from PyPI after three retries (`tunnel error: unsuccessful`). Retrying with `uv run --offline` also could not proceed because `litellm==1.86.1` was not present in the local cache. A package-scoped retry also failed before collection when `starlette==1.1.0` could not be fetched for the `mcp` dependency. These failures are dependency/bootstrap environment limitations, not workspace code failures.

Backend lint/typecheck status:

```bash
make lint
```

The configured backend lint target also did not reach the repository lint step because `uv sync --frozen --extra "postgresql"` could not fetch `crosshair-tool==0.0.104` for the dev dependency chain. The Makefile currently states that no backend type checker is configured after dependency installation succeeds.

A targeted no-sync Ruff check was able to run against the workspace backend implementation and focused tests:

```bash
uv run --no-sync ruff check src/backend/base/langflow/api/v1/workspace.py src/backend/base/langflow/services/workspace src/backend/base/langflow/schema/message.py src/backend/base/langflow/tests/services/workspace src/backend/base/langflow/tests/api/v1/test_workspace.py src/backend/base/langflow/tests/services/database/models/workspace src/backend/tests/unit/api/v1/test_workspace.py
```

Result: passed (`All checks passed!`).

### Final TopBar/cancel/notification validation on 2026-06-07

The final Agent Workspace backend validation focused on the APIs added for Stop, TopBar refresh, notification summary, initial prompt context, and stream/reducer compatibility.

```bash
UV_NO_SYNC=1 uv run pytest src/backend/base/langflow/tests/services/workspace -q
```

Result: passed (`154` tests). This suite covers workspace service behavior, schema serialization, TopBar summary aggregation, notification attention aliases, soft cancel persistence, terminal cancel conflicts, message/initial-run context, and stream event normalization.

```bash
UV_NO_SYNC=1 uv run pytest src/backend/base/langflow/tests/api/v1/test_workspace.py -q
```

Result: passed (`39` tests, `1` warning). This suite covers the canonical workspace API routes for cancel, TopBar summary, shared sessions, run detail, stream routing, branch/export, and non-disclosing not-found behavior.

```bash
UV_NO_SYNC=1 uv run pytest src/backend/tests/unit/api/v1/test_workspace.py -q
```

Result: failed with existing legacy/unit-suite expectations that do not match the current canonical workspace route behavior and date-relative output. Representative failures were shared-workspace tests expecting `200` while the test app returned `403 Forbidden` for auto-login without explicit shared identity, plus `timeLabel` assertions expecting `153d` while the current 2026-06-07 clock produced `156d`.

```bash
UV_NO_SYNC=1 uv run pytest src/backend/tests -q
```

Result: failed during collection before workspace-specific assertions because the repository-wide backend suite imports Docling chunking tests that require the optional `semchunk` dependency (`docling-core[chunking]`). This is an environment/dependency limitation for the repository-wide suite, not evidence of an Agent Workspace cancel/TopBar regression.

A normal syncing run was also attempted:

```bash
uv run pytest src/backend/tests/unit/services/workspace -q
```

Result: failed before pytest execution because `uv` could not download `anthropic==0.104.1` through the configured package tunnel. The no-sync canonical workspace suites above were used for executable backend validation in the already-provisioned environment.

### Shared runtime verifier handoff note on 2026-06-07

Root cause for the shared-runtime Postman failure was that the generic run verifier joined the virtual shared `WorkspaceRun.flow_id` to the real `Flow.id`, so runs created through `POST /api/v1/workspace/shared/flows/{source_flow_id}/runs` could be rejected by generic `/api/v1/workspace/runs/{run_id}/...` endpoints even though the shared create route had succeeded.

The fix is a shared-aware verifier that falls back from owner/private real-flow access to current-user shared virtual namespace verification. That fallback reads persisted run metadata `source_flow_id` / `sourceFlowId`, verifies the source flow is public for the current user, derives the expected namespace with `compute_virtual_flow_id(current_user.id, source_flow_id)`, and compares it to `WorkspaceRun.flow_id` without trusting any client-supplied `virtual_flow_id`.

The expected Postman runtime validation sequence now returns `200 OK` for runtime detail, TopBar, messages, events, ops, trace, guardrails, and evidence endpoints reached with the returned run id, and returns `409 Conflict` on duplicate cancel after the first persisted soft-cancel transition succeeds.

### Export UI contract and redaction verification

The Agent Workspace RunHeader export action uses `GET /api/v1/workspace/runs/{run_id}/export?format=json` and `GET /api/v1/workspace/runs/{run_id}/export?format=markdown` for persisted runs only. Local session shells must not call the export API.

The backend returns a frontend-safe export payload or Markdown attachment after run access verification. Unsupported formats return `422`. The frontend downloads the returned blob and may display only a safe QA summary for browser-test verification. That summary must not expose secret/password/token/API-key/credential values, private prompts, hidden reasoning, or raw tool input/output; redaction must be verified by assertions against the downloaded blob/API response and by ensuring the in-app preview/status never renders restricted content.

## Final regression pass — 2026-06-10

This pass did not add backend API behavior. It revalidated that the documented Agent Workspace UI contract still maps to the existing backend endpoints and records the environment-limited backend test status.

### Validated backend contract

- Shared first-prompt promotion uses `POST /api/v1/workspace/shared/flows/{source_flow_id}/runs` to create a run shell from `sourceFlowId`, `sessionId`, and `title` only. The initial prompt, files, selected evidence scope, and selected agent are intentionally sent later through `POST /api/v1/workspace/runs/{run_id}/messages/stream`.
- Run detail, messages, trace summary/detail/events, guardrails, evidence, memory, ops, export, attachment, cancel, approval, and Scope Lock patch endpoints remain run-scoped and require an accessible persisted run id.
- Run export supports `format=json` and `format=markdown`; optional trace/evidence/memory/ops sections are permission checked and export events are recorded with redacted payload metadata.
- Attachment upload persists a sanitized basename and safe storage metadata; API responses should expose safe filename, MIME type, byte size, storage URI/metadata, and selected evidence scope id without leaking client paths.
- Evidence scope selection uses API-provided scope ids. Prompt and attachment payloads include only a selected, enabled, UUID-backed evidence scope id.
- Memory and export redaction remains backend-owned; clients must display redacted values as returned and must not reconstruct hidden raw values.
- Unauthorized scoped memory/export operations can still return controlled 403 responses, but the current UI contract avoids unhandled 403s by disabling local-shell/no-run actions and handling persisted-run mutation errors.

### Backend command results

- `cd src/backend/base && pytest langflow/tests/services/workspace -q` ❌ failed in the ambient Python 3.14 environment before running tests: `ModuleNotFoundError: No module named 'langflow'` and `ModuleNotFoundError: No module named 'fastapi'`.
- `cd src/backend/base && uv run pytest langflow/tests/services/workspace -q` ⚠️ could not complete because `uv` attempted to fetch missing dev dependency `types-markdown==3.10.2.20260518` from PyPI and the environment returned a tunnel/connect failure.
- `cd src/backend/base && pytest langflow/tests/api/v1/test_workspace.py -q` ❌ failed in the ambient Python 3.14 environment before running tests: `ModuleNotFoundError: No module named 'langflow'`.
- `cd src/backend/base && uv run pytest langflow/tests/api/v1/test_workspace.py -q` ⚠️ could not complete because `uv` attempted to fetch missing dev dependency `devtools==0.12.2` from PyPI and the environment returned a tunnel/connect failure.

### Release note

Frontend targeted tests and build pass, but backend regression tests could not execute in this container because dependencies are not installed and `uv` dependency fetches are blocked. Release status is therefore **Conditionally ready** only after the two backend pytest commands pass in a fully provisioned environment.

## Workspace attachment runtime contract — 2026-06-16

Workspace attachment upload responses now distinguish audit/display metadata from runtime file references. `WorkspaceRunAttachmentRead` includes both `uri` and `filePath`; clients must pass `filePath` or `uri` to `/messages/stream` `files[]`, never the attachment audit `id`.

Run-scoped uploads continue to create a `workspace_run_attachment` audit row and preserve max-file-size validation. Shared pre-run uploads use `POST /api/v1/workspace/shared/flows/{source_flow_id}/attachments`, verify the public source flow, store bytes in the authenticated user's derived shared workspace namespace, and return a runtime path without creating a run attachment row.


## Conversation cleanup boundary

The frontend main panel now renders shared conversation messages through feature-owned conversation primitives. Backend run-message APIs remain available for persisted run message fallback/export/debug/test use. Attachment upload responses continue to expose `id` for audit/display correlation and `filePath`/`uri` for runtime execution; clients must only send `filePath` or `uri` values in runtime `files[]`.

## Step 12 validation note

No backend/API files changed during the final Workspace Main Panel conversation validation pass, so backend workspace service/API tests were not rerun for this frontend-only update. The frontend-side validation still confirms the runtime attachment boundary: uploaded attachment ids remain audit/display metadata, while runtime prompt `files[]` values are derived from `filePath`/`uri` rather than `attachmentId`.

## Review hardening coverage — 2026-06-17

The review hardening pass reclassified backend contracts against existing tests. Shared default sessions use the server-derived virtual flow id and title `Default Session`; shared rename writes display-title metadata while preserving stable `MessageTable.session_id` and `WorkspaceRun.session_id`; shared message/session APIs preserve flow/user isolation and reject AUTO_LOGIN fallback persistence without explicit identity; attachment APIs return runtime `uri`/`filePath` values while treating `WorkspaceRunAttachment.id` as audit/display metadata. Existing focused service/API tests cover these contracts, so this pass did not change backend production behavior.

## Review follow-up hardening — 2026-06-17

Workspace session run-overlay selection is now covered by service tests for active `RUNNING`/`BLOCKED` preference, latest `updated_at`, and latest `created_at` fallback. Backend validation commands were attempted exactly as requested but failed during collection in this container because the ambient Python path/dependencies are not provisioned (`langflow`/`sqlmodel` unavailable), and `uv run` could not fetch missing packages due the PyPI tunnel failure.

## 2026-06-17 backend overlay validation note

WorkspaceRun session overlay selection is explicitly ordered as active `RUNNING`/`BLOCKED` first, then newest `updated_at`/`created_at`, then run id for deterministic ties. This selection only chooses overlay title/status/run id and must not mutate conversation `session_id` scope. Local backend runtime validation is environment-blocked by missing dependencies / PyPI tunnel failure; CI or a prepared local env must run the workspace service and API tests before merge.

## Workspace conversation sync fix pass — 2026-06-17

No backend files changed in branch `codex/workspace-conversation-sync-ui-dev` (base local ui-dev-equivalent head `152a8236`). The recent trace enum persistence files, including Alembic versions and trace model/tests/query files, were intentionally left untouched. Backend workspace tests were not run because this pass changed only frontend conversation synchronization and documentation.

Frontend authenticated conversation fetching now sends both `source_flow_id` and `session_id` to the shared messages endpoint while retaining frontend filtering as a safety guard. Anonymous/AUTO_LOGIN no-run execution is documented as a temporary frontend limitation: without a public-build adapter in this pass, the client stores a completed unavailable assistant message rather than opening a WorkspaceRun or leaving a never-ending streaming placeholder.

## Conversation sync blocker follow-up — 2026-06-17

No backend implementation changed. Frontend session-exact fetching and cache behavior were validated with the AgentWorkspacePage integration suite passing locally. The no-run anonymous/AUTO_LOGIN path remains frontend-local and does not call shared create-run APIs; it stores a completed unavailable assistant message until a public-build adapter is implemented. Upload-button files and trace enum/migration/model/query files were preserved untouched.

## Runtime guardrails/evidence bridge — 2026-06-21

Workspace runtime guardrail and evidence writes are internal service operations only; no client-write REST endpoints were added for either surface. The internal writer method `WorkspaceRunService.record_guardrail_decision` verifies owned/current-user shared run access, stores or updates a guardrail check, appends a guardrail event, and emits a sanitized `guardrail.check.updated` run event. The internal writer method `WorkspaceRunService.record_evidence_source` verifies the same run boundary, stores a sanitized evidence source, and emits `evidence.source.created` for targeted client refetch.

The event contract names are stable and intentionally narrow: `guardrail.check.updated` means Guardrails data for that run changed, and `evidence.source.created` means Evidence source data for that run changed. Frontend stream handling should use those names for targeted refetch rather than broad workspace refreshes.

Runtime metadata remains allowlisted and redacted before storage in frontend-facing workspace records. The evidence source metadata allowlist may carry sequence/message/tool/policy/source identifiers, table/document/source metadata, rank/score/freshness/confidence, and safe URI/domain/title fields. It must not carry raw SQL, prompts, reasoning/chain-of-thought, raw tool input/output/payloads, secrets, tokens, passwords, credentials, API keys, or other raw tool payloads.

Evidence source ordering is deterministic for replay and UI inspection: numeric `metadata.sequence` first, then numeric `metadata.rank`, then `created_at`, then source id. Safe table/query/api/file/document/knowledge-base source names are visible for accessible runs unless restricted/private/confidential metadata flags are present, in which case the existing redacted-name contract is preserved.

## Runtime bridge review hardening — 2026-06-21

Follow-up review hardening keeps all runtime bridge writes server-side while tightening frontend-visible redaction. Guardrail check read models are now populated from `metadata_json` explicitly instead of Pydantic alias-based SQLModel attribute validation. Guardrail event messages are stored as safe display text when messages contain sensitive runtime context such as SQL, prompts, raw tool payloads, secrets, tokens, credentials, or API-key-like material.

Evidence redaction now fails closed for unknown source types, honors both snake_case and camelCase restricted-name flags, suppresses source-identifying metadata when the evidence source name is redacted, and applies the same redacted display name plus sequence/rank ordering in run-detail payloads and the dedicated evidence endpoint.

## Runtime bridge classification hardening — 2026-06-21

Guardrail display-message sanitization treats prompt-labeled runtime content as unsafe, not only raw SQL or secret-like key names. Evidence runtime metadata preserves server-side restriction and classification flags (`visibility`, `access`, `restricted*`, `classification`, `dataClassification`) so original runs and branch-copied runs keep the same redaction decisions while client-safe metadata continues to omit those control flags and source-identifying fields when names are redacted.

## Workspace build stream heartbeat and no-answer failures

Workspace run streaming consumes the build queue directly rather than using the Playground `create_flow_response()` streaming path. The Workspace stream therefore maintains its own build-queue activity heartbeat while it is waiting for queue output. This keeps quiet but valid long-running builds from being cancelled solely because no SSE-visible queue event was emitted for a watchdog interval.

A Workspace run is only marked `COMPLETED` after visible assistant output has been observed, either as a non-empty `message.delta` or as a visible assistant `message.created` event. A `message.completed` event does not establish visible output by itself; it only completes an answer that was already visible. Hidden or empty assistant `add_message` events remain trace-only diagnostics and do not count as an answer. If the build ends without visible assistant output, Workspace marks the run `FAILED`, emits a `workspace.error`, and records a safe trace diagnostic with `reason="no_visible_assistant_response"`. If the build is cancelled or the queue closes before an answer, Workspace records `reason="build_cancelled"` and also fails the run.

The diagnostic payload includes only safe counters, run/session/job identifiers, and event counts. It must not include raw SQL, raw tool input/output, private prompts, credentials, tokens, or reasoning content.

Runtime observations for Evidence and Guardrails continue to be written through the Workspace observation recorder. Evidence sources are emitted as `evidence.source.created`; guardrail decisions are emitted as `guardrail.check.updated`. Empty-state UI distinguishes a completed answer with no evidence from a failed/no-answer run where evidence and guardrails are unavailable.

## Workspace runtime preflight and smoke-flow contracts

Before Agent Workspace starts a flow build, the Workspace runtime runs a safe preflight over the saved execution flow. The preflight migrates the flow payload and fails early for Workspace-incompatible state instead of starting the build and waiting for a hidden runtime exception.

Preflight currently blocks these cases:

- **Missing components:** if payload migration reports `component-not-found-with-hint`, the run fails before build start with `workspace.error` text `Missing component: <component>`. The trace event payload uses `reason="workspace_flow_preflight_failed"`, includes `missingComponents`, `nodeLocations`, `sourceFlowId`, and `runId`, and deliberately does not emit a later `no_visible_assistant_response` diagnostic for the same run.
- **Policies Generate mode:** Policies nodes configured for **Generate** are blocked in Workspace runtime. The preflight failure uses the same `workspace_flow_preflight_failed` trace reason and points `nodeLocations` at the offending Policies node. Use **Guard** mode for Workspace execution.

The preflight payload is safe for the Trace inspector. It contains component names, node ids, run id, and source flow id only; it must not include raw SQL, prompts, tool payloads, credentials, tokens, API keys, secrets, or reasoning content.

### Policies Generate vs Guard in Workspace runtime

The Policies component has two distinct activities:

- **Generate** runs ToolGuard buildtime and writes guard artifacts under `tmp_toolguard/{project_name}/`. This is a development/build step and is not supported inside Agent Workspace runtime preflight.
- **Guard** loads previously generated guard artifacts and wraps tools for runtime policy checks. Workspace smoke and production flows should use Guard mode so runtime policy decisions can be recorded in the Guardrails tab.

If a flow still contains a Generate-mode Policies node, Workspace marks the run failed before build start, emits `workspace.error`, and records a `workspace_flow_preflight_failed` trace event. Generate guard artifacts outside Workspace, save the flow with Policies set to Guard, and rerun the Workspace session.

### Smoke flow expected outputs

The Workspace runtime smoke flows are intentionally deterministic:

- **Memory store:** the smoke flow Custom Component memory probe with a non-private scope returns `MEM_STORED: <key>=<value>` and writes a memory observation. With `private`, `sensitive`, or `restricted` scope, the visible result is key-only: `MEM_STORED: <key>`.
- **Memory recall:** the smoke flow Custom Component memory probe returns `MEM_RECALLED: <key>=<value>` for non-private scopes and `MEM_RECALLED: <key>` for private/sensitive/restricted scopes. Recall does not write a new memory observation.
- **Memory clear:** the smoke flow Custom Component memory probe returns `MEM_CLEARED: <key>` and writes a delete memory observation.
- **Policies Evidence smoke:** the repository-owned smoke fixture uses a static visible answer to validate the conversation path. It is expected to include:

  ```text
  Active customers by support plan:
  - Business: 2
  - Enterprise: 2
  Company data used: yes
  ```

  The fixture's in-memory SQL node may not record Evidence metadata unless the runtime is wired to a seeded database or another source that emits evidence observations. Do not treat `queryHash` evidence as guaranteed for the repository-owned smoke fixture. When Evidence metadata is recorded, frontend-facing evidence and guardrail records must remain sanitized and must not store raw SQL, table row payloads, secrets, or API keys.
