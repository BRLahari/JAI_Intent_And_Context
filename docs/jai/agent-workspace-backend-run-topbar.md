# Backend API - Get Workspace Run TopBar Summary

## Overview

`GET /api/v1/workspace/runs/{run_id}/topbar` returns the payload-free summary used by the always-visible `WorkspaceTopBar`. It accepts run ids from both owner/private real-flow runs and current-user shared/public virtual runs created through `POST /api/v1/workspace/shared/flows/{source_flow_id}/runs`. It is optimized for lightweight refreshes after run status, stage, metric, approval, or notification changes, so the frontend can update persistent run chrome without reloading the full run detail payload.

This endpoint is **not** a replacement for `GET /api/v1/workspace/runs/{run_id}`. Consumers that need full run detail, tab content, events, messages, memory, evidence, traces, guardrails, or raw operational records must call the dedicated detail or child-resource endpoints.

## Request

```http
GET /api/v1/workspace/runs/{run_id}/topbar
```

| Field | Requirement |
| --- | --- |
| `run_id` | UUID of the workspace run to summarize. |
| Authentication | Requires the normal workspace `CurrentActiveUser` authentication dependency. Unauthenticated requests fail with the standard authentication error before run lookup. |
| Run access | Requires either owner/private real-flow ownership or current-user shared/public virtual-run access. In both modes, `WorkspaceRun.created_by` must match the current user; shared/public access is derived server-side from run metadata `source_flow_id` / `sourceFlowId`, the public source flow, and `compute_virtual_flow_id(current_user.id, source_flow_id)`. |

## Non-disclosure behavior

Missing and unauthorized runs both return the same not-found response:

```json
{
  "detail": "Run not found"
}
```

The endpoint intentionally returns `404` for both cases so callers cannot distinguish nonexistent run ids from run ids that exist but belong to another user, another shared virtual namespace, or a source flow that is not public.

## Response schema

Responses serialize with frontend camelCase aliases.

```ts
type WorkspaceRunTopBarResponse = {
  id: string;
  title: string;
  status: "PENDING" | "RUNNING" | "BLOCKED" | "COMPLETED" | "FAILED" | string;
  environment: string;
  scope: string;
  tenant: string;
  display: {
    environmentChipText: string;
    scopeChipText: string;
    scopeLocked: boolean;
    tenantChipText: string;
    topBarTitle: string;
    statusText: "PENDING" | "RUNNING" | "BLOCKED" | "COMPLETED" | "FAILED" | string;
    progressLetters: string[];
    metricsText: {
      step: string;
      elapsed: string;
      events: string;
      p95: string;
      tokens: string;
      cost: string;
    };
    approvalsText: string;
    notificationAttentionCount: number;
    runHeaderChipValues: {
      runId: string;
      path: string;
    };
  };
  stages: Array<{
    id: string;
    label: string;
    status: "PENDING" | "ACTIVE" | "BLOCKED" | "DONE" | "FAILED" | string;
    position: number;
  }>;
  metricsText: {
    step: string;
    elapsed: string;
    events: string;
    p95: string;
    tokens: string;
    cost: string;
  };
  approvalSummary: {
    pendingCount: number;
  };
  notificationSummary: {
    warningCount: number;
    errorCount: number;
    attentionCount: number; // attention-derived, not unread/read-state
  };
};
```

## Example response

```json
{
  "id": "3f6f4c0b-3f41-4ef4-9504-47b30b4d05a1",
  "title": "Route topbar run",
  "status": "RUNNING",
  "environment": "prod",
  "scope": "route-scope",
  "tenant": "tenant-route",
  "display": {
    "environmentChipText": "prod",
    "scopeChipText": "route-scope",
    "scopeLocked": true,
    "tenantChipText": "tenant-route",
    "topBarTitle": "Route topbar run",
    "statusText": "RUNNING",
    "progressLetters": ["F", "S"],
    "metricsText": {
      "step": "1/2",
      "elapsed": "10s",
      "events": "2",
      "p95": "120 ms",
      "tokens": "250",
      "cost": "0.25 USD"
    },
    "approvalsText": "1 pending",
    "notificationAttentionCount": 2,
    "runHeaderChipValues": {
      "runId": "RUN-3F6F4C0B",
      "path": "planner > executor"
    }
  },
  "stages": [
    {
      "id": "f1a2d70c-74a0-4c0d-bcb9-1ba218cd97cb",
      "label": "First",
      "status": "DONE",
      "position": 10
    },
    {
      "id": "cf1dcf9a-75a5-4ad7-9990-3dc88d985b04",
      "label": "Second",
      "status": "ACTIVE",
      "position": 20
    }
  ],
  "metricsText": {
    "step": "1/2",
    "elapsed": "10s",
    "events": "2",
    "p95": "120 ms",
    "tokens": "250",
    "cost": "0.25 USD"
  },
  "approvalSummary": {
    "pendingCount": 1
  },
  "notificationSummary": {
    "warningCount": 1,
    "errorCount": 1,
    "attentionCount": 2
  }
}
```

`display.metricsText` and top-level `metricsText` are intentionally the same display-ready values. The duplicate top-level field lets `WorkspaceTopBar` consume metrics without traversing the full display object.

## Stage ordering

Stages are returned in ascending `position` order. If two stages have the same `position`, `started_at` is used as the secondary ascending order. Only the safe stage summary fields are returned: `id`, `label`, `status`, and `position`.

`display.progressLetters` is derived from the first character of each returned stage label, uppercased, preserving the same stage order.

## Approval and notification counts

The notification summary used by the current TopBar bell is intentionally embedded in this TopBar response. There is no separate notifications-summary endpoint for the always-visible TopBar; clients must read `notificationSummary.warningCount`, `notificationSummary.errorCount`, and `notificationSummary.attentionCount` from `GET /api/v1/workspace/runs/{run_id}/topbar`. A standalone notifications summary API is optional and only needed for a dedicated bell list or drawer. These are attention counts derived from event levels, not unread counts or read-state counts.

- `approvalSummary.pendingCount` counts `WorkspaceApprovalRequest` rows whose case-normalized status is `PENDING`.
- `display.approvalsText` is `"{pendingCount} pending"` when one or more pending approvals exist; otherwise it is `"—"`.
- `notificationSummary.warningCount` counts run events whose normalized payload `level` is `warning`.
- `notificationSummary.errorCount` counts run events whose normalized payload `level` is `error`.
- `notificationSummary.attentionCount` counts run events whose normalized payload `level` is one of `warning`, `error`, or `attention`; it is attention-derived and must not be interpreted as unread or read-state.
- Event level normalization trims surrounding whitespace and lowercases the value. Missing or blank levels do not contribute to warning, error, or attention counts. They contribute to the persisted-event fallback used by `metricsText.events` when no event-count metric exists.
- `display.notificationAttentionCount` mirrors `notificationSummary.attentionCount` so the full-detail and lightweight TopBar display contracts use the same attention semantics. Any legacy `display.unreadNotificationsCount` field is a backward-compatible alias for the same attention count, not read state.

## Metric selection rules

The endpoint reads only TopBar metric names and returns display strings rather than raw metric rows.

| Display field | Accepted metric names | Selection and formatting |
| --- | --- | --- |
| `metricsText.p95` | `p95`, `p95_ms`, `latency_p95`, `latency_p95_ms` | Select the first matching metric after sorting all TopBar metrics by `recorded_at` descending and then `id` descending. Format as `<value>` plus ` <unit>` when a unit exists. |
| `metricsText.tokens` | `tokens`, `token_count`, `total_tokens` | Uses the same newest-matching selection and display formatting. |
| `metricsText.cost` | `cost`, `cost_usd`, `total_cost` | Uses the same newest-matching selection and display formatting. |
| `metricsText.events` | `events`, `event_count`, `total_events` | Select the newest matching metric and format it like the other metric values. If no event-count metric exists, fall back to the count of persisted `WorkspaceRunEvent` rows. |

Additional metric display values:

- `metricsText.step` is `"{completedStages}/{totalStages}"` when stages exist; otherwise it is `"—"`.
- `metricsText.elapsed` is computed from `started_at` to `completed_at` when the run is complete, or from `started_at` to the current time while still running. Runs without `started_at` return `"—"`.
- Missing p95, token, or cost metrics return `"—"`; missing event-count metrics fall back to the persisted run-event count.

## Safe fields allowlist

The response is limited to the following safe, display-oriented fields:

- Run summary: `id`, `title`, `status`, `environment`, `scope`, and `tenant`.
- Display chips and labels: `display.environmentChipText`, `display.scopeChipText`, `display.scopeLocked`, `display.tenantChipText`, `display.topBarTitle`, `display.statusText`, `display.progressLetters`, `display.approvalsText`, `display.notificationAttentionCount`, and `display.runHeaderChipValues`.
- Display metrics: `display.metricsText` and top-level `metricsText` with `step`, `elapsed`, `events`, `p95`, `tokens`, and `cost`.
- Stage summaries: `stages[].id`, `stages[].label`, `stages[].status`, and `stages[].position`.
- Counts: `approvalSummary.pendingCount`, `notificationSummary.warningCount`, `notificationSummary.errorCount`, and `notificationSummary.attentionCount`.

## Explicitly excluded data

This endpoint must not include or embed:

- full events or event lists;
- event payloads;
- messages;
- memory ledger entries or memory values;
- evidence data;
- trace details or trace summaries;
- raw operational metric rows;
- guardrail checks;
- tool-choice payloads;
- attachments;
- raw metadata, including raw run `metadata_json` values.

If a TopBar refresh needs any excluded data, call the dedicated child endpoint for that tab or resource instead of expanding this summary contract.
