# Agent Workspace UI Layout

## Phase 1: Page Shell Refactor

### New shell structure
The Agent Workspace page shell now uses a full-height row layout:

- Outer shell: `h-screen w-screen overflow-hidden`
- Main row: `flex h-full w-full`
- Left sidebar: first child in row, full-height by parent inheritance
- Right workspace column: `flex min-w-0 flex-1 flex-col`
- Top bar: rendered inside the right workspace column
- Content row under top bar: `flex min-h-0 flex-1` with main panel + inspector panel

### Why the sidebar is full-height
The JAI workspace target treats the run list as persistent navigation. Making the sidebar a first-class full-height column keeps it visually stable and independent from right-side workspace content scrolling.

### Why `WorkspaceTopBar` belongs to the right workspace
The top bar controls run and execution context for the workspace content area, not global navigation. Nesting it in the right column prevents it from spanning across the left sidebar and aligns it to the workspace surface it governs.

### Layout notes
- Removed shell dependency on `h-[calc(100vh-44px)]` in favor of flexbox `min-h-0` sizing.
- Existing dark/light theme behavior and mock data wiring remain unchanged.
- `AlertDisplayArea` remains fixed and unchanged.

### Commands run and results
- `npm install --no-fund` ⚠️ failed due to npm registry access policy (`403 Forbidden` in this environment).
- `npm run lint` ⚠️ failed due pre-existing repository-wide Biome issues unrelated to this change.
- `npm run type-check` ⚠️ failed due pre-existing repository-wide TypeScript issues unrelated to this change.
- `npm run test -- src/pages/AgentWorkspacePage/__tests__/index.test.tsx` ✅ passed.
- `npm run build` ✅ passed.

## Phase 2: RunSidebar JAI Layout Refactor

### Sidebar anatomy
- Full-height sidebar remains the first column in the workspace row.
- Top branding block now lives in the sidebar and includes JAI logo + "Agentic Workspace" product label.
- "New run" action sits directly below branding.
- Search input remains local-state driven.
- Filter row is single-line, with overflow fallback.
- Run list remains scrollable (`min-h-0 flex-1 overflow-y-auto`).
- User profile remains pinned at the bottom with a top border.

### Width decision
- Sidebar width changed from `w-[265px]` to `w-[288px]`.
- `288px` is the smallest increment that keeps the larger filter tabs readable and one-row at standard desktop widths without forcing global style hacks.

### Filter no-wrap rule
- Filters now use `flex-nowrap` in an inner row.
- Container adds `overflow-x-auto` as fallback only.
- Wrapping behavior (`flex-wrap`) is intentionally removed to prevent "Failed" from dropping below "Pending".

### Typography adjustments
- New run button: `text-[13px]`, stable `h-11` height.
- Search input: `text-[13px]`.
- Filter tabs: `text-[12px]` and `h-[30px]`.
- Run titles remain `text-[13px]`.
- Run metadata remains `text-[11px]`.

### Accessibility updates
- Preserved `aria-label` on create button and search input.
- Added `aria-pressed` on filter buttons.
- Added `aria-current="true"` on selected run items.

### Tests added
- Added `RunSidebar` unit tests for branding, controls, filter count, no-wrap class, filter behavior, search behavior, and selected-run fallback state.

## Phase 3: Header Hierarchy + Tab Synchronization

### Header hierarchy refinement
- `WorkspaceTopBar` remains the run-context/control strip and no longer reserves logo space.
- `RunHeader` was compacted to a tighter height (`48px`) with preserved actions (Branch, Export, menu).
- `WorkspaceTabs` remains directly below `RunHeader` and the layout no longer introduces any extra empty separator row between header/tabs/content.

### Unwanted bar root cause and fix
- The visual noise came from stacked header/tabs density and spacing, not a separate functional row.
- The fix was an incremental compaction and overflow cleanup:
  - compact `RunHeader` height and typography,
  - preserve single tabs row with existing nav,
  - keep conversation content immediately following tab navigation.

### Top bar overflow strategy
- Stage chips are no longer gated behind `2xl` visibility.
- The stage-chip group now uses horizontal overflow behavior to preserve all critical stage states on narrower viewports.
- Top-bar pills were increased from 10px text to 11px for readability; icon action buttons were increased from 24px to 28px hit size.

### Tab synchronization model
- `activeTab` is now owned by `AgentWorkspacePage`.
- `RunMainPanel` and `RunInspectorPanel` both consume the same controlled `activeTab` and `onTabChange`.
- `RunInspectorPanel` local fallback tab state was removed to avoid uncontrolled divergence.
- Clicking tabs in either main or inspector updates the same state source.

### Tests added
- Added `src/frontend/src/pages/AgentWorkspacePage/__tests__/workspace-layout.test.tsx` to cover:
  - top-bar context rendering (including stage chips and approvals/notifications),
  - run-header key controls and compact structure,
  - synchronized tab state between main tabs and inspector tabs.

### Commands run and results
- `cd src/frontend && npm run lint` ⚠️ failed due existing repository-wide lint violations outside `AgentWorkspacePage`.
- `cd src/frontend && npm run type-check` ⚠️ command script includes `vite` after `tsc` and does not terminate in this non-interactive check workflow.
- `cd src/frontend && npm run test -- src/pages/AgentWorkspacePage/__tests__/workspace-layout.test.tsx src/pages/AgentWorkspacePage/__tests__/index.test.tsx` ✅ passed.
- `cd src/frontend && npm run build` ✅ passed.

## Phase 4: Conversation Column + Composer + Result Card

### Main conversation column strategy
- `ConversationThread` keeps the outer scroll contract (`flex-1 min-h-0 overflow-y-auto`).
- Added an inner centered wrapper with `w-full max-w-[760px] mx-auto` semantics (`self-center`) to keep message width readable on wide screens.
- Added `data-testid="conversation-centered-column"` for stable layout assertions in tests.

### Message readability updates
- Message body text increased to 14px equivalent (`text-sm`).
- Metadata/timestamps remain at 12px (`text-xs`).
- Existing theme tokens/colors were preserved.

### StepListCard spacing updates
- Row height increased to 35px (from 30px).
- Step text increased to 13px.
- Status markers (done/active/pending) were preserved.
- Long labels now use safer truncation containment with `min-w-0` + `flex-1` in the left row content.

### ToolChoiceCard compact vs non-compact behavior
- `compact=false` (main conversation): responsive card grid (`1/2/3` columns based on breakpoint) with stronger selected card styling via existing selected border/background logic.
- `compact=true` (inspector): keeps vertical compact list behavior.
- Rendering logic remains shared; layout differences are class-based conditionals.
- Added stable test hooks:
  - `tool-choice-layout-main`
  - `tool-choice-layout-compact`

### Result card mock-data strategy
- Added optional `mockResult` on `AgentWorkspaceRun` for UI-only result rendering.
- Added static mock payload in `constants.ts` (headline, summary, insight, and Q2/Q3 comparison rows).
- Added a new analyzed/result section in `ConversationThread`:
  - short analysis narrative,
  - simple CSS-only comparison bars (no chart library),
  - no backend calls.

### Prompt composer layout
- `WorkspacePromptInput` now uses a centered inner wrapper matching conversation max-width (`max-w-[760px]`).
- Composer remains in bottom section of `RunMainPanel`.
- Textarea uses 14px typography (`text-sm`).
- Chip/button row includes overflow fallback (`overflow-x-auto`) to avoid layout breaks on narrow widths.

### Vertical layout stability (`RunMainPanel`)
- Prompt container and trace console heights are now explicitly `shrink-0` to preserve bottom visibility.
- `ConversationThread` remains the scrollable area in the `min-h-0` flex column chain.

### Tests added
- Added `src/frontend/src/pages/AgentWorkspacePage/__tests__/conversation-components.test.tsx` covering:
  - ConversationThread core message rendering, planning cards, result section, centered wrapper,
  - StepListCard status markers and long labels,
  - ToolChoiceCard compact/non-compact layout modes + selected summary/score rendering,
  - WorkspacePromptInput controls, typing, shortcut submit, callbacks, centered wrapper.

### Commands run and results
- `cd src/frontend && npm run test -- src/pages/AgentWorkspacePage/__tests__/conversation-components.test.tsx src/pages/AgentWorkspacePage/__tests__/workspace-layout.test.tsx src/pages/AgentWorkspacePage/__tests__/index.test.tsx` ✅ passed.
- `cd src/frontend && npm run lint` ⚠️ failed due existing repository-wide lint violations outside `AgentWorkspacePage` scope.
- `cd src/frontend && npm run type-check` ⚠️ script runs `tsc` followed by `vite` and does not produce a finite non-interactive completion signal for this workflow.
- `cd src/frontend && npm run build` ✅ passed.

## Phase 5: Trace Console + Right Inspector Readability/Scroll Refinement

### Trace Console structure and tab behavior
- Trace console header typography was raised to readable 12px-equivalent (`text-xs`) and split into two horizontal regions: tabs on the left and run stats on the right.
- Tabs and stats now each have horizontal overflow fallback (`overflow-x-auto`) to preserve one-line readability instead of wrapping/compressing text.
- Collapse/expand control remains in place and unchanged in behavior.
- Trace tab fallback behavior remains unchanged when `run.trace.tabs` is empty.

### Trace Console height and overflow strategy
- Replaced fixed `41/162` assumptions at the main panel level with clearer compact/expanded sizing:
  - collapsed container: `h-[56px]`
  - expanded container: `h-[208px]`
- Trace console body now uses `min-h-0 flex-1 overflow-auto` so content scrolling remains internal.
- View-level content (`Timeline`, `Raw events`, `Guardrails`, `Retries`) now fills available trace body height and scrolls internally when needed.

### Trace views refinements
- **Timeline**:
  - Improved lane/axis readability (`text-xs`) and lane spacing.
  - Added horizontal overflow fallback with a minimum timeline canvas width for narrow viewports.
  - Preserved lane/segment alignment model while preventing bottom clipping.
- **Raw events**:
  - Improved row/header spacing and readability.
  - Kept monospace where useful (time/lane columns), normal text for detail.
  - Added badge-like status treatment (`ok`, `warning`, `error`) with theme-consistent surface/border colors.
  - Added minimum table width to keep columns readable with horizontal overflow on narrow layouts.
- **Guardrails**:
  - Metric grid made responsive (`2 / 3 / 6` columns at narrow/medium/wide).
  - Improved metric text hierarchy for labels and values.
- **Retries / latency**:
  - Refined bar row spacing and timestamp/value alignment.
  - Preserved metric cards (`p50/p95/max/retries`).
  - Added explicit empty state for no latency samples.

### Right inspector width and scroll strategy
- Inspector width adjusted to `360px` to balance readability and preserve central workspace width.
- Maintained `shrink-0` and `overflow-hidden` on panel shell.
- Internal content remains scrollable via `overflow-y-auto` with `min-h-0` to avoid page-level overflow.
- Increased inspector tab/section typography for readability while preserving current data behavior and strict typing.

### Tests added
- Added `src/frontend/src/pages/AgentWorkspacePage/__tests__/trace-console-inspector.test.tsx` covering:
  - `TraceConsoleHeader` controls, labels, tabs, stats, tab click callback.
  - `TraceConsoleBar` collapsed/expanded behavior and fallback tabs.
  - `TraceTimeline` lane and axis rendering checks.
  - `TraceRawEvents` table/header/status mapping visibility checks.
  - `TraceGuardrailsView` card rendering.
  - `TraceRetriesView` metrics and empty-state handling.
  - `RunInspectorPanel` overview rendering, tab switching callback, and compact `ToolChoiceCard` rendering.

### Commands run and results
- `cd src/frontend && npm run test -- src/pages/AgentWorkspacePage/__tests__/trace-console-inspector.test.tsx src/pages/AgentWorkspacePage/__tests__/conversation-components.test.tsx src/pages/AgentWorkspacePage/__tests__/workspace-layout.test.tsx src/pages/AgentWorkspacePage/__tests__/index.test.tsx` ✅ passed.
- `cd src/frontend && npm run lint` ⚠️ failed due pre-existing repository-wide Biome issues outside `AgentWorkspacePage` scope.
- `cd src/frontend && npm run type-check` ⚠️ project script runs `tsc` followed by `vite`; in this non-interactive workflow it does not provide a finite completion signal for this validation step.
- `cd src/frontend && npm run build` ✅ passed.

## Phase 6: Final Regression Pass

### Final component hierarchy
- `AgentWorkspacePage`
  - `RunSidebar` (left, full height)
  - right column (`WorkspaceTopBar` + content row)
    - `RunMainPanel` (`RunHeader` + `WorkspaceTabs` + `ConversationThread` + `WorkspacePromptInput` + `TraceConsoleBar`)
    - `RunInspectorPanel` (`InspectorTabs` + synchronized tab content)

### Final layout rules
- Sidebar remains fixed-width (`w-[288px]`) and full-height (`h-full`) in page row.
- Main workspace column is `flex-1 min-w-0 flex-col`; top bar is scoped to this column.
- Main content row remains `flex min-h-0 flex-1` to preserve internal scroll areas.
- Filter controls remain no-wrap (`flex-nowrap`) with horizontal overflow fallback.
- Conversation and composer remain centered via shared max-width wrapper.

### Header / unwanted-bar fix status
- No extra header bar is rendered between `RunHeader` and `WorkspaceTabs`.
- Header compactness and tab continuity remain preserved.

### Trace Console and Inspector scroll strategy
- Trace console keeps collapsed/expanded fixed heights with internal overflow.
- Trace views (`Timeline`, `Raw events`, `Guardrails`, `Retries`) keep internal scroll behavior.
- Inspector remains fixed-width with internal vertical scrolling.

### Accessibility regression checks
- Filter controls expose selected state with `role="tab"` + `aria-selected` (and keep `aria-pressed`).
- Main and inspector tabs expose selected state with `role="tab"` + `aria-selected`.
- Prompt composer submit shortcut supports both Ctrl+Enter and Cmd+Enter.

### Final test plan and commands run
- `cd src/frontend && npm run check-format` (fails due unrelated repository-wide Biome diagnostics).
- `cd src/frontend && npm run lint` (same unrelated repository-wide diagnostics).
- `cd src/frontend && npm run test -- src/pages/AgentWorkspacePage/__tests__/index.test.tsx src/pages/AgentWorkspacePage/__tests__/RunSidebar.test.tsx src/pages/AgentWorkspacePage/__tests__/workspace-layout.test.tsx src/pages/AgentWorkspacePage/__tests__/conversation-components.test.tsx src/pages/AgentWorkspacePage/__tests__/trace-console-inspector.test.tsx` (pass).
- `cd src/frontend && npm run build` (pass).

### Known limitations
- UI still uses `MOCK_AGENT_WORKSPACE_RUN` for workspace run payloads.
- Backend stream/run control wiring remains TODO.
- Result visualization card remains mock/static until backend result APIs are connected.
- This pass validates layout behavior via unit/integration tests; viewport matrix smoke and full e2e require dedicated Playwright coverage for this page route.

## Phase 0: Backend Workspace Skeleton

### Backend API surface
- Added a versioned Agent Workspace router at `/api/v1/workspace`.
- Future Agent Workspace APIs should remain under the `/api/v1/workspace` prefix.

#### `GET /api/v1/workspace/flows/{flow_id}/runs`

Returns a cursor-paginated run list for one flow owned by the current active user. This endpoint powers the sidebar run list and exposes only sanitized list metadata.

**Request**

- Authentication: required; caller must resolve through the current active user dependency.
- Path parameters:
  - `flow_id: UUID` — flow identifier whose workspace runs should be listed. The flow must belong to the current active user.
- Query parameters:
  - `q: string | null` — optional case-insensitive search term matched against the run title and allowlisted agent-name metadata.
  - `status: string | string[] | null` — optional lifecycle status filter. The API accepts comma-separated values (`RUNNING,COMPLETED`) and repeated query values after the app middleware normalizes comma-separated lists. Values are normalized case-insensitively to the frontend lifecycle enum.
  - `limit: number` — optional page size, default `20`, minimum `1`, maximum `100`.
  - `cursor: string | null` — optional opaque cursor returned by the previous page.

**Supported statuses**

`status` accepts any comma-separated subset of:

- `RUNNING`
- `PENDING`
- `BLOCKED`
- `COMPLETED`
- `FAILED`

Invalid status values return `422 Unprocessable Entity` and include the allowed status list in the validation detail.

**Frontend filter mapping**

The sidebar filter chips should map to API status filters as follows:

- `active` → `RUNNING`
- `pending` → `PENDING,BLOCKED`
- `failed` → `FAILED`

Completed runs can be fetched with `status=COMPLETED` when a completed/history view needs them.

**Responses**

- `200 OK`: returns `WorkspaceRunListResponse`.
- `400 Bad Request`: returned when `cursor` cannot be decoded as a valid workspace run cursor.
- `404 Not Found`: returned when the flow does not exist or is not authorized for the current user. The not-authorized case intentionally uses the same missing-run response so the API does not leak cross-user flow or run existence.
- `422 Unprocessable Entity`: returned by FastAPI/Pydantic query/path validation, including invalid UUID path values, invalid `limit`, or invalid status filters.

**`WorkspaceRunListResponse` response schema**

The schema field is `next_cursor`, serialized to the frontend as `nextCursor` by the API's camelCase aliasing:

```ts
type WorkspaceRunListResponse = {
  items: Array<{
    id: string; // UUID
    title: string;
    agentName: string;
    status: "PENDING" | "RUNNING" | "BLOCKED" | "COMPLETED" | "FAILED";
    timeLabel: string;
  }>;
  nextCursor: string | null; // schema field: next_cursor
};
```

Empty state response:

```json
{
  "items": [],
  "nextCursor": null
}
```

The list response does not expose raw secrets, prompts, hidden reasoning, credentials, raw tool payloads, or raw metadata payloads.

#### `POST /api/v1/workspace/flows/{flow_id}/runs`

Creates a new pending workspace run for one flow owned by the current active user.

**Request**

- Authentication: required; caller must resolve through the current active user dependency.
- Path parameters:
  - `flow_id: UUID` — flow identifier for the run. The flow must belong to the current active user.
- Body:

```ts
type WorkspaceRunCreate = {
  title?: string; // default: "Untitled run", 1..255 chars when provided
  initialMessage?: string | null; // max 10,000 chars; accepted for persistence only, not echoed by this endpoint
  tenantId?: string | null; // accepted for shape compatibility but not trusted for persistence
  environment?: string | null; // max 255 chars
  scope?: string | null; // server currently persists "user" scope only
};
```

Unknown body fields are rejected by the write schema. The server derives tenant and scope from trusted server-side identity: tenant is read from current-user tenant/workspace/organization attributes when available, and client-supplied `tenantId` is not trusted; scope is persisted as `user` unless the client already supplied `user`.

**Initial-message behavior**

When `initialMessage` is present, the backend persists it as the first user message for the generated workspace run session, with session metadata linking the message to the workspace run and current user. The create response does not echo the initial message and does not expose hidden prompts or any raw prompt/tool payload data.

**Responses**

- `200 OK`: returns `WorkspaceRunSummary` for the created run.
- `404 Not Found`: returned when the flow does not exist or is not authorized for the current user. The not-authorized case intentionally uses the same missing-run response so the API does not leak cross-user flow existence.
- `422 Unprocessable Entity`: returned by FastAPI/Pydantic path/body validation.

**`WorkspaceRunSummary` response schema**

```ts
type WorkspaceRunSummary = {
  id: string; // UUID
  flowId: string; // UUID
  sessionId: string | null;
  traceId: string | null; // UUID
  title: string;
  status: "PENDING" | "RUNNING" | "BLOCKED" | "COMPLETED" | "FAILED";
  tenantId: string | null;
  environment: string | null;
  scope: string | null;
  createdBy: string | null; // UUID
  parentRunId: string | null; // UUID
  createdAt: string; // ISO datetime
  updatedAt: string; // ISO datetime
  startedAt: string | null; // ISO datetime
  completedAt: string | null; // ISO datetime
  failedAt: string | null; // ISO datetime
  display: WorkspaceRunDisplayInfo | null;
};
```

New runs start as `PENDING`, receive a generated `sessionId`, and return only the sanitized summary fields above.

#### `PATCH /api/v1/workspace/runs/{run_id}`

Updates safe display-level fields for one workspace run owned by the current active user.

**Request**

- Authentication: required; caller must resolve through the current active user dependency.
- Path parameters:
  - `run_id: UUID` — workspace run identifier. The run must belong to a flow owned by the current user and must have been created by the current user.
- Body:

```ts
type WorkspaceRunUpdate = {
  title?: string | null; // 1..255 chars when provided
  scopeLocked?: boolean | null;
  pinned?: boolean | null;
  metadata?: Record<string, unknown> | null;
};
```

Safe mutable fields are limited to:

- `title`
- `scopeLocked` / stored `scope_locked`
- `pinned`
- `metadata.scope_locked`
- `metadata.scopeLocked`
- `metadata.pinned`

The `metadata` object is not a generic raw-metadata write surface: only the allowlisted display flags above are copied into run metadata, and unrelated metadata keys are ignored.

Forbidden immutable fields include run identity, ownership, tenancy, execution state, and timestamps: `id`, `flowId`, `sessionId`, `traceId`, `status`, `tenantId`, `environment`, `scope`, `createdBy`, `parentRunId`, `createdAt`, `updatedAt`, `startedAt`, `completedAt`, and `failedAt`. Unknown top-level fields are rejected by the write schema.

**Responses**

- `200 OK`: returns the updated `WorkspaceRunSummary`.
- `404 Not Found`: returned when the run does not exist, belongs to a foreign flow, or belongs to an owned flow but was created by another user. These foreign-resource cases intentionally use the same missing-run response so the API does not leak cross-user run existence.
- `422 Unprocessable Entity`: returned by FastAPI/Pydantic path/body validation, including attempts to send forbidden immutable fields as unknown top-level body fields.

The patch response preserves the sensitive-data boundary: it does not expose raw secrets, prompts, hidden reasoning, credentials, raw tool payloads, or arbitrary raw metadata payloads.

#### `GET /api/v1/workspace/runs/{run_id}`

Returns the frontend-ready Agent Workspace run detail payload for one run that belongs to and was created by the current active user. The route is authenticated and must resolve the caller through the current active user dependency before exposing run state.

**Request**

- Authentication: required; caller must be the current active user.
- Path parameters:
  - `run_id: UUID` — workspace run identifier. The run must belong to a flow owned by the current user and must have been created by the current user.

**Responses**

- `200 OK`: returns `WorkspaceRunDetail`.
- `404 Not Found`: returned when the run does not exist or is not authorized for the current user. The not-authorized case intentionally uses the same missing-run response so the API does not leak cross-user run existence.
- `422 Unprocessable Entity`: returned by FastAPI/Pydantic path validation when `run_id` is not a valid UUID path value. The validation detail includes a UUID parsing error for invalid UUID strings.

**`WorkspaceRunDetail` response schema**

The API serializes fields with frontend camelCase aliases. The exact top-level response shape is:

```ts
type WorkspaceRunDetail = {
  id: string; // UUID
  flowId: string; // UUID
  sessionId: string | null;
  traceId: string | null; // UUID
  title: string;
  status: "PENDING" | "RUNNING" | "BLOCKED" | "COMPLETED" | "FAILED";
  tenantId: string | null;
  environment: string | null;
  scope: string | null;
  createdBy: string | null; // UUID
  parentRunId: string | null; // UUID
  createdAt: string; // ISO datetime
  updatedAt: string; // ISO datetime
  startedAt: string | null; // ISO datetime
  completedAt: string | null; // ISO datetime
  failedAt: string | null; // ISO datetime
  display: WorkspaceRunDisplayInfo | null;
  runDisplayId: string;
  agentName: string;
  agentPath: string;
  tenant: string;
  initiatedBy: string;
  currentStep: number;
  totalSteps: number;
  plan: WorkspaceRunPlanStep[];
  approval: Record<string, unknown>;
  uncertainty: Record<string, unknown>;
  evidence: Record<string, unknown>;
  guardrails: Record<string, unknown>;
  trace: Record<string, unknown>;
  metadataJson: Record<string, unknown>; // intentionally empty; raw run metadata is not exposed
  stages: WorkspaceRunStageRead[];
  toolChoices: WorkspaceToolChoiceRead[];
  metrics: WorkspaceRunMetricRead[];
  events: WorkspaceRunEventRead[];
  guardrailChecks: WorkspaceGuardrailCheckRead[];
  guardrailEvents: WorkspaceGuardrailEventRead[];
  evidenceSources: WorkspaceEvidenceSourceRead[];
  approvalRequests: WorkspaceApprovalRequestRead[];
  memoryEntries: WorkspaceMemoryEntryRead[];
  traceEvents: Record<string, unknown>[];
  memoryLedger: Record<string, unknown>[];
  opsEvalMetrics: Record<string, unknown>[];
  latencySamples: Record<string, unknown>[];
  stageSummary: Record<string, number>;
  messageSummary: WorkspaceMessageSummary | null;
  traceSummary: WorkspaceTraceSummary | null;
};
```

The frontend-required camelCase fields include `runDisplayId`, `agentName`, `agentPath`, `startedAt`, `initiatedBy`, `currentStep`, `totalSteps`, `toolChoices`, `guardrailChecks`, `guardrailEvents`, `evidenceSources`, `traceEvents`, `memoryLedger`, `opsEvalMetrics`, and `latencySamples`.

**Display object schema**

`display`, when present, is serialized as:

```ts
type WorkspaceRunDisplayInfo = {
  environmentChipText: string;
  scopeChipText: string;
  scopeLocked: boolean;
  tenantChipText: string;
  topBarTitle: string;
  statusText: "PENDING" | "RUNNING" | "BLOCKED" | "COMPLETED" | "FAILED";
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
  unreadNotificationsCount: number;
  runHeaderChipValues: {
    runId: string;
    path: string;
  };
};
```

The display contract explicitly includes `environmentChipText`, `scopeChipText`, `scopeLocked`, `tenantChipText`, `topBarTitle`, `statusText`, `metricsText.step`, `metricsText.elapsed`, `metricsText.events`, `metricsText.p95`, `metricsText.tokens`, `metricsText.cost`, `approvalsText`, `unreadNotificationsCount`, `runHeaderChipValues.runId`, and `runHeaderChipValues.path`.

**Trace and sensitive-data boundary**

The run detail endpoint returns trace summaries and references only. It does not expose raw trace payloads, hidden prompts, secrets, credentials, hidden reasoning, or raw tool payloads in the `trace`, `traceEvents`, `events`, or related summary fields. Child read schemas intentionally omit raw JSON payload fields such as stage/tool/metric/check/source `metadataJson`, event `payloadJson`, and memory-entry `value`; run-level `metadataJson` is returned as an empty object while allowlisted display arrays are sanitized before serialization.

### Backend service and schema scaffolding
- Added the `langflow.services.workspace` package as the home for workspace service code and frontend-compatible read schemas.
- Added string enum contracts for run status (`PENDING`, `RUNNING`, `BLOCKED`, `COMPLETED`, `FAILED`) and stage status (`DONE`, `ACTIVE`, `PENDING`, `BLOCKED`).
- Added read-schema placeholders for run summaries/details, display metadata, stages, tool choices, metrics, and API error responses.

### Database model scaffolding
- Added workspace SQLModel table skeletons under `langflow.services.database.models.workspace` for runs, events, stages, tool choices, attachments, guardrail records, evidence, approvals, memory, and ops metrics.
- `WorkspaceRun` includes indexed flow/session/trace/tenant/creator/parent fields, timezone-aware timestamp defaults, frontend-compatible enum storage, JSON metadata, and the Phase 0 composite indexes.
- No Alembic migration was added in this phase; persistence rollout remains deferred until the migration pattern and product scope are confirmed.

### Backend tests added
- Added unit coverage for authenticated router import/registration at `/api/v1/workspace`, permission-denied handling, and unknown workspace route handling.
- Added schema validation coverage for frontend-compatible workspace statuses, invalid status rejection, and `WorkspaceRunDetail` serialization, including the no-raw-payload/no-secret boundary for run detail responses.
- Added model construction coverage for `WorkspaceRun` and `WorkspaceRunEvent`, including required run indexes.

### Review and verification follow-up
- Reviewed the Phase 0 backend skeleton for route registration, authentication posture, frontend-compatible schema contracts, and SQLModel construction safety.
- Tightened the hidden workspace registration check so it depends on the current active user before any future workspace endpoint exposes run-related state.
- Re-ran the focused backend workspace tests after documentation updates and kept the known Phase 0 persistence limitation unchanged: no Alembic migration is included yet.
