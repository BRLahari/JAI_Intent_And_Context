# Agent Workspace Inspector Panel Implementation Notes

## Implementation summary

`RunInspectorPanel` is the only visible diagnostic tab strip for Agent Workspace run diagnostics. The inspector owns the user-facing `Overview`, `Trace`, `Guardrails`, `Evidence`, `Memory`, and `Ops` tab surface, including tab selection, warning dots, loading/error states, and action affordances for the sections it renders.

`RunMainPanel` is conversation-only. Keep the main workspace area focused on the selected run header, conversation thread, prompt composer, and the centered conversation layout. Do not reintroduce duplicate Trace/Guardrails/Evidence/Memory/Ops diagnostic tabs in the main panel; diagnostic navigation belongs in `RunInspectorPanel`.

## Data ownership

`AgentWorkspacePage` owns the state and orchestration for the Agent Workspace page. Keep these responsibilities in the page-level owner instead of moving them into section components:

- Selected workspace session and selected workspace run state, including reconciliation with shared-session data and stream updates.
- Inspector `activeTab` state and the `setActiveTab` handler passed to `RunInspectorPanel`.
- Query enablement for run-scoped and tab-scoped data. Diagnostic queries should only enable for persisted runs and the relevant active inspector tab or visible trace-console mode.
- Run, tab, and console queries, including run detail, top bar summary, messages, guardrails, evidence, trace summary, trace detail, memory, ops, and run events.
- Mutations and action state for creating, streaming, canceling, branching, exporting, patching, approval resolution, memory rollback, and memory export.
- Stream-event invalidation and refetch routing, including preserving the inspector tab and panel width while refreshing only the caches implied by the stream reducer.
- Retry handlers for messages, inspector sections, trace-console data, and top-bar refresh behavior.
- Warning-dot computation for inspector tabs, based on persisted-run session state, normalized guardrail, trace, evidence, memory, ops, query-error, and action-error signals. No-session/local-shell states suppress all dots; lazy `undefined` section data is not treated as empty endpoint data; Trace dots do not depend on the active Trace tab.

## Runtime observability contract

- **Guardrails data ownership:** Policies/ToolGuard runtime decisions are written by the backend runtime bridge and flow to `GET /api/v1/workspace/runs/{run_id}/guardrails`. The Guardrails inspector tab owns display of these runtime checks/events, including tool name, status, and safe reason. Generated guard code is not rendered as the main Guardrails tab content.
- **Evidence data ownership:** Company data sources referenced by runtime components are written by the backend runtime bridge and flow to `GET /api/v1/workspace/runs/{run_id}/evidence`. Evidence rows must contain sanitized source references only, not raw payloads, prompts, raw SQL, secrets, tokens, credentials, or raw tool input/output.
- **Stream events:** The canonical stream events for targeted refresh are `guardrail.check.updated` for Guardrails data and `evidence.source.created` for Evidence data. Reducer flags should invalidate/refetch only the affected query family plus required run chrome, and must not reset inspector navigation or layout state.
- **Evidence empty state:** When no company data source was referenced for a run, `/evidence` returns empty source arrays and the Evidence inspector renders an explicit empty state instead of treating the lazy query as a warning.
- **Diagnostic navigation:** Keep Overview, Trace, Guardrails, Evidence, Memory, and Ops navigation owned by `RunInspectorPanel`. Runtime observability updates may refresh data, but they must not create a new tab or move diagnostic tabs into the center conversation panel.

## Normalizers

- `src/frontend/src/pages/AgentWorkspacePage/normalizeGuardrailsSection.ts`
  - Normalizes dedicated `/guardrails` response data plus the run-detail fallback into the guardrails inspector display model.
  - Preserves backend-compatible status values and check/event rows. Summary fields use valid API values when present; missing or invalid fields derive passed/total/status from normalized checks and events so partial or empty summaries remain accurate. Legacy persisted runs remain inspectable when the dedicated response is absent.
- `src/frontend/src/pages/AgentWorkspacePage/normalizeEvidenceSection.ts`
  - Normalizes `/evidence` response data into summary cards, source rows, confidence labels, freshness labels, and freshness items.
  - Ensures redacted evidence source names stay redacted in display strings.
- `src/frontend/src/pages/AgentWorkspacePage/normalizeMemorySection.ts`
  - Normalizes `/memory` response data into ledger rows and safety-summary cards.
  - Protects redacted memory values by preferring `redactedValue` over raw `value`, renders rows as sanitized `key = safeValue` text (or key-only when no safe value exists), computes rollback eligibility, and summarizes write/redaction/scope counts.
- Trace normalization currently lives in `src/frontend/src/pages/AgentWorkspacePage/index.tsx`.
  - `normalizeTraceInspector` maps trace summary and trace detail responses into inspector summary/detail data, raw/warning events, retry groups, lanes, segments, timeline fallback data, and section-level trace payloads.
  - Adjacent trace helpers in the same file normalize timeline items, handoff rows, raw events, run events, retry groups, and aggregate event fallback data.
- Ops normalization currently lives in `src/frontend/src/pages/AgentWorkspacePage/index.tsx`.
  - `normalizeOpsSection` maps ops metrics, signals, latency samples, regression-watch data, computed timestamps, and summary metrics into the Ops inspector display model.
  - Adjacent ops helpers in the same file resolve snake_case/camelCase metric names and merge ops metrics back into run chrome where needed.

## Action and refetch behavior

- Memory rollback is available only for persisted runs. When a rollback succeeds, invalidate/refetch the memory ledger, run detail, and run events; also refetch trace-console raw events when the raw-events console is enabled. Rollback pending state tracks the clicked memory entry id, disables all rollback buttons while one rollback mutation is in flight, and shows `Rolling back…` only on the target row. Preserve the selected inspector tab, inspector width, and centered conversation layout during this refresh.
- Memory export is available only for persisted runs. It requests the memory ledger export in JSON format, creates a browser download named `workspace-run-<runId>-memory.json`, and reports export errors through memory action state without changing the selected inspector tab.
- Trace Replay remains hidden from real execution and disabled in the Trace summary UI until a real backend replay mutation contract exists. The current visible button is intentionally disabled and documents that the replay mutation contract is not finalized.
- Stream invalidation must follow the reducer flags emitted for each canonical event. Invalidate/refetch only the affected query families: run detail, top bar, messages, events, trace, trace summary, guardrails, memory, or ops.
- Stream refreshes must not reset `activeTab`, inspector width, trace-console collapse/height, or the main conversation layout. Stream events may update cached run/message data and trigger targeted refetches, but diagnostic navigation remains parent-owned UI state.
- Top-bar refresh always refetches top-bar summary and messages, then refetches only the active diagnostic section: Trace summary/detail for `trace`, Guardrails for `guardrails`, Evidence for `evidence`, Memory for `memory`, Ops for `ops`, and no extra section for `overview`.
- Retry handlers should call the exact query refetch for the failed surface and should not broaden into unrelated run-wide refreshes unless the action contract requires it.

## Review fixes (June 2026)

- Warning dots remain gated by persisted-run session state: no selected session and local-shell sessions show no dots, lazy Evidence data stays quiet until the `/evidence` query returns data or an error, and Trace warnings/errors/retries persist even when the Trace tab is inactive.
- Memory ledger rendering displays sanitized `key = safeValue` text and treats `redactedValue` as authoritative. Raw memory values must never appear when a redacted value is present.
- Guardrails summary normalization derives passed/total/status from checks and events when `summary` is absent or invalid, preserving useful partial-payload behavior.
- Top-bar Approvals opens Inspector Overview so `BlockedSection` exposes Approve, Deny, and Review actions without moving those actions into Guardrails.
- Evidence `freshnessScore` accepts percentage and fractional `0–1` values; fractional values normalize to percentage scale before display and stale-dot evaluation.
- Ops partial payloads normalize missing arrays/metrics to empty-state-friendly defaults instead of crashing, and Trace Replay remains disabled/hidden from execution until a real replay mutation contract exists.

## Testing checklist

- `cd src/frontend && npm run test -- src/pages/AgentWorkspacePage`
- `cd src/frontend && npm run type-check`
- docs/manual markdown path check: verify `docs/jai/agent-workspace-inspector-panel-implementation-notes.md` exists, is committed, and contains the required headings in order.
- When repo-wide lint/type/test commands fail for reasons unrelated to this inspector-panel work, record the exact command, the fact that it is unrelated, and representative failures with file paths, line numbers, and error messages. Do not summarize unrelated failures generically; include enough detail for the next maintainer to reproduce and triage them.

## Runtime evidence observation helper

Runtime components can now call `lfx.observability.workspace.emit_evidence_source(...)` to record a sanitized evidence-source reference for the Agent Workspace Evidence tab. Synchronous component code that may run in a worker thread can use `emit_evidence_source_nowait(...)`, which schedules recording on the workspace recorder event loop. Both helpers are intentionally no-op unless a workspace observation context and recorder have been installed by the backend runtime.

The helper accepts `source_type`, optional display `name`, optional `confidence` and `freshness`, plus safe scalar metadata. It drops common raw-payload and secret-bearing metadata keys such as raw SQL, raw document text, prompts, tokens, credentials, raw tool input/output, and API responses. Components should prefer identifiers and hashes, for example `queryHash`, `documentId`, `sourceId`, `chunkId`, `page`, `section`, `title`, `uri`, or `url`.

The initial low-risk integrations are deliberately narrow:

- SQL Database query execution emits a `table` evidence source when a simple `FROM <table>` reference can be identified, otherwise `query`, with `queryHash` instead of raw SQL. File-backed database paths are not emitted as evidence metadata.
- Knowledge Base retrieval emits capped `knowledge_base` evidence for retrieved chunks using safe metadata identifiers and ranking/score metadata, never the retrieved document text. Restriction/classification flags are preserved from both top-level metadata and `source_metadata` with the most restrictive value winning, suppress source-identifying metadata when present, URL/URI query credentials are stripped, and vector distances are not recorded as confidence.

## Failed/no-answer inspector empty states

The inspector must not imply that no company data was referenced when a run failed before producing a visible assistant answer. For a completed run with no evidence rows, Evidence shows “No company data was referenced for this answer.” For a failed/no-answer run, Evidence shows that evidence is unavailable because the run failed before producing an answer. Guardrails uses the same distinction: completed runs can show an empty checks/events state, while failed runs show a neutral unavailable state if policy checks did not run.

Trace diagnostics from the Workspace build stream include `no_visible_assistant_response` and `build_cancelled` reasons so a failed run is explainable even when the only build artifacts are hidden/empty assistant `add_message` trace events.

## Memory, Evidence, and Guardrails tab states

The inspector distinguishes successful empty results from unavailable diagnostics:

- **Success with rows:** the tab renders normalized rows/cards from the dedicated endpoint or run-detail fallback. Evidence rows show sanitized source references only; Memory rows prefer `redactedValue` and sanitized key/value display; Guardrails rows show policy check/event status, tool name, and safe reason.
- **Empty success:** a completed run can legitimately have no rows. Evidence shows that no company data was referenced for the answer. Guardrails shows an empty checks/events state when policy checks did not run. Memory shows an empty ledger state when no memory observations were recorded.
- **Failed or no-answer:** if a run fails before visible assistant output, the tabs must not imply successful absence of data. Evidence and Guardrails show neutral unavailable states when sources or checks did not run; Memory can still show observations that were recorded before failure, but otherwise uses an unavailable/empty distinction that matches the run status.

Trace diagnostics explain failed/no-answer runs. `no_visible_assistant_response` means the build ended without any non-empty visible assistant output. Hidden or empty assistant `add_message` events are trace diagnostics only and do not count as an answer. `workspace_flow_preflight_failed` means Workspace blocked the flow before build start, for example because a component is missing or a Policies node is still in Generate mode.

### Workspace runtime preflight inspector behavior

When preflight fails, the stream starts with the initial `run.status.updated` transition to `RUNNING`, then yields the user `message.created`, `workspace.error`, a trace diagnostic, and the final `run.status.updated` transition to `FAILED`. The Trace tab should surface the safe diagnostic payload; Evidence and Guardrails should show failed/unavailable states unless runtime observations already exist. The preflight diagnostic payload may include node ids and component names, but it must not display raw SQL, prompts, tool payloads, secrets, tokens, credentials, or API keys.


### Build startup and timeout diagnostics in the inspector

The Trace tab should treat `workspace.build.started` as the first positive signal that preflight passed and build execution began. Preflight/build-start happens before the backend yields the first SSE envelope, so a stream that starts with a preflight failure should not show a build-start marker.

Build first-event and idle-timeout failures are failed/no-answer states. Trace should surface the safe timeout diagnostic, while Evidence and Guardrails should show unavailable states unless runtime observations were recorded before the timeout. These timeout diagnostics must contain only safe ids, counters, component names, and node ids. Diagnostics must use the persisted run UUID, not a `RUN-*` display id.

The inspector must not render `end_vertex`/`build_data` raw payloads. Only backend-mapped, sanitized assistant-visible text belongs in the conversation. Raw build payloads, hidden outputs, tool data, SQL, prompts, secrets, credentials, tokens, API keys, and reasoning traces remain excluded from Inspector user-facing fields unless a dedicated sanitized diagnostic endpoint exposes a safe summary.

### no_visible_assistant_response guard semantics

The Workspace runtime marks a run `COMPLETED` only after observing visible assistant output. Visible output is either a non-empty assistant `message.delta` or a visible assistant `message.created` event. A `message.completed` event does not establish visibility by itself; it only completes an answer that was already made visible by a delta or created event. If the build finishes with only hidden or empty assistant artifacts, Workspace marks the run `FAILED`, emits `workspace.error`, and records a safe trace diagnostic with `reason="no_visible_assistant_response"`.

Preflight failures are separate: a run that fails with `workspace_flow_preflight_failed` should not also receive `no_visible_assistant_response`, because no build was started.
