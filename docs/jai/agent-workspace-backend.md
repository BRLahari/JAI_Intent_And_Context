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
