# Agent Workspace Backend APIs

## Phase 4: Trace, events, guardrails, and evidence

All Agent Workspace backend APIs are mounted under `/api/v1/workspace` and require the current active user. Run-scoped APIs verify the workspace run through the owning flow and the run creator before returning data, so foreign runs are reported as `404 Run not found` without disclosing whether the run exists.

### Events

`GET /api/v1/workspace/runs/{run_id}/events`

Query parameters:

| Name | Type | Default | Notes |
| --- | --- | --- | --- |
| `level` | string | `null` | Optional comma-separated or repeated filter. Matched against the normalized event payload `level`. |
| `event_type` | string | `null` | Optional comma-separated or repeated filter. |
| `limit` | integer | `100` | Must be between `1` and `100`. |
| `cursor` | string | `null` | Cursor returned by a previous response. |

The endpoint returns `items` and `nextCursor`. Events are ordered by `createdAt`, `sequence`, and `id`. Event payloads are recursively redacted before serialization; sensitive keys such as tokens, credentials, private prompts, hidden reasoning, and raw tool payloads are replaced with `[REDACTED]`.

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

- `timeline`: payload-free event summaries derived from workspace run events.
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

The evidence scopes endpoint returns scopes available to the current user across owned flows, or for a single owned flow when `flow_id` is provided. Client-provided `tenant_id` values never expand access; they only narrow results after server-side validation. Shared scopes (`user_id = null`) and current-user scopes are included, while foreign-user scopes and denied tenants are excluded.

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

Phase 5 keeps the Agent Workspace API under `/api/v1/workspace`. All run-scoped endpoints verify that the run belongs to the current user's owned flow and that the current user created the workspace run before returning or mutating data. Approval resolution additionally joins the approval to its run before applying the same ownership checks, so foreign approvals are reported as `404 Run not found` without disclosing whether the approval exists.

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

Request body:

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

Camel-case aliases are also accepted by the API (`fromMessageId`, `copyEvidenceScope`, `copyMemoryScope`, `copyToolChoices`, and `initialMessage`). The service verifies source-run access, validates that an optional branch boundary message belongs to the source run conversation, and creates a new `WorkspaceRun` with:

- `parentRunId` set to the source run id;
- `flowId`, `tenantId`, `environment`, and `scope` copied from trusted source-run fields server-side;
- `createdBy` set to the current user;
- `status` initialized to `PENDING`.

Branching does not mutate the source run. Evidence sources, memory entries, and tool choices are copied only when the matching request flag is enabled and the server-side copy policy allows it. Branch creation writes `run.branched` on the source run and `run.branch.created` on the child run. Foreign source runs return `404 Run not found` and do not create a child run.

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

JSON exports return a structured object with `run`, `messages`, `audit`, and any permitted optional sections: `trace`, `evidence`, `memory`, and `opsMetrics`. Markdown exports render the same redacted export data as a downloadable `text/markdown` response.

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

Phase 6 keeps the Agent Workspace API under `/api/v1/workspace`. Run-scoped memory and ops endpoints first verify that the workspace run belongs to a flow owned by the current user and that the run was created by the current user. Endpoints that also address a memory entry join the entry back to the verified run before mutating it. Foreign resources must not disclose existence: foreign runs, entries attached to another run, entries on a foreign flow, and entries owned by another user return `404 Run not found` or an equivalent non-leaking not-found response.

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

- The run must pass the standard run ownership check before any rows are loaded.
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

- The service verifies run ownership, then verifies that `memory_entry_id` belongs to the verified run.
- The source memory entry must have `rollbackAllowed: true`; otherwise the request returns `400`.
- Tenant-scoped rollbacks require the tenant rollback permission or server-side tenant rollback flag in addition to read access.
- Rollback never edits or deletes the original memory entry. It creates a new append-only ledger record with `operation: "rollback"`, `rolledBack: true`, `memoryEntryId` set to the source entry, `rollbackAllowed: false`, and the supplied `reason`.
- The rollback response is the newly-created ledger row, with the same value redaction rules used by the memory ledger endpoint.

Audit behavior:

- Each successful rollback writes a `memory.rollback.created` `WorkspaceRunEvent` on the run.
- The audit payload records the source memory entry id, rollback entry id, and reason after workspace event redaction.

Foreign runs, entries from another run, entries on a foreign flow, or entries attached to a run created by another user return `404 Run not found` or an equivalent non-leaking not-found response.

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

- The run must pass the standard run ownership check.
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
