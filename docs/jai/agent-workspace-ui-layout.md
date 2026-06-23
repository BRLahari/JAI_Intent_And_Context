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
- `npm run lint` ⚠️ failed with repository-wide Biome diagnostics outside this docs/layout scope; representative messages in the latest validation include `NodeDescription/index.tsx:194 lint/a11y/noStaticElementInteractions`, Playwright utility `noConsole`, and GenericNode/ListSelection `noExplicitAny` diagnostics.
- `npm run type-check` ⚠️ failed with repository-wide TypeScript diagnostics outside this docs/layout scope; representative messages in the latest validation include GenericNode `TS2739` fixture/prop errors, `NodeInputField` missing `inspectionPanel`, and dropdown test prop-shape errors.
- `npm run test -- src/pages/AgentWorkspacePage/__tests__/workspace-layout.test.tsx src/pages/AgentWorkspacePage/__tests__/index.test.tsx src/pages/AgentWorkspacePage/__tests__/conversation-components.test.tsx` ✅ passed.
- `npm run test -- src/controllers/API/queries/workspace/__tests__/use-shared-workspace-hooks.test.ts src/pages/AgentWorkspacePage/components/RunHeader.test.tsx` ✅ passed.
- `npm run build` ✅ passed.

## Current `AgentWorkspacePage` frontend scope

`AgentWorkspacePage` currently targets public/shared flow URLs only. It fetches `/workspace/:id/` with `public: true`, requires `flow.access_type === "PUBLIC"`, and redirects or shows the existing unavailable path for private, missing, or non-public flows.

Owner/private backend workspace routes exist and continue to use real owned flow ids, but they are not wired into this page. Future private workspace support requires separate frontend routing plus the owner/private session list/create/rename/delete hooks instead of reusing the public/shared page contract.

## Session-first new run behavior

- Clicking **New run** creates a local Agent Workspace session shell in the sidebar immediately.
- The local shell is prompt-ready and intentionally has a stable `sessionId` but no `runId` while the user is composing.
- A persisted `workspace_run` is created and bound to that local session later, on first execution or first message, only after the shared session list proves shared persistence is available for the current visitor. The `runId` is optional until that first prompt promotion succeeds.
- First-message promotion in the current page calls
  `POST /api/v1/workspace/shared/flows/{source_flow_id}/runs` with a
  run-creation contract that includes only the shared `sourceFlowId`, selected
  local `sessionId`, and session `title`, then updates the same sidebar item with
  the returned `runId` and status while preserving the sidebar `sessionId`.
  Promotion changes `isLocalShell` from `true` to `false` and attaches
  `runId`/status. The first prompt text is then sent exactly once to
  `POST /api/v1/workspace/runs/{run_id}/messages/stream`; create-run
  intentionally does not receive `initialMessage`, `files`, `evidenceScopeId`, or
  `agentName` so the streaming endpoint remains the single owner of first-prompt
  persistence and assistant execution. The composer may render a temporary
  client-only user message for immediate feedback while `/messages/stream` is in
  flight, but the persisted server message returned by `/messages/stream`
  replaces that optimistic copy. `/messages/stream` is the single authoritative
  persistence path for Agent Workspace user prompts; runtime `ChatInput` echoes
  without `sessionMetadata.workspace_run_id` are backend-hidden compatibility
  rows and must not be rendered as a second user message. Refreshes and message
  refetches must dedupe by session/user/text and must not render both the
  optimistic first prompt, a runtime input echo, and the persisted server copy.
  Owner/private flows have a backend route at
  `POST /api/v1/workspace/flows/{flow_id}/runs`, but that route is not used by
  `AgentWorkspacePage` today.
- If the shared session list returns the identity gate (`401`/`403` for anonymous or `AUTO_LOGIN` fallback), the page marks shared persistence unavailable. First-message submission from a local shell does not call shared create-run, shows "Sign in required to persist Agent Workspace runs.", keeps the local shell selected with no `runId`, and leaves the prompt retryable.
- If promotion fails after shared persistence is available, the local shell stays selected with no `runId`, the prompt remains retryable, and the UI shows an error without creating a replacement session.
- This keeps sidebar navigation responsive while preserving a stable session id once backend schema support is available.

## Composer tools and attachment tray layout

The Agent Workspace composer keeps the footer focused on the `+` tools trigger, Entry label, and Send/Stop controls. Attach files and AI rename live in the `+` tools menu; Select evidence scope and Select agent remain intentionally hidden while their state plumbing is preserved.

The composer uses a compact fixed height when no attachments are present. When pending or uploaded attachments exist, the RunMainPanel composer slot expands to an attachment-aware height that can fit the textarea, a full bounded attachment tray, and the footer without clipping. The textarea keeps a non-zero `min-h-[52px]` minimum height so attachment chips cannot squeeze the prompt area out of view.

Attachment chips render only in the bounded `WorkspaceAttachmentTray` block between the textarea and footer. The tray may wrap or scroll within its max height, but it must never be absolutely positioned over the prompt input, and file chips must never render inside the footer. Send remains visible and usable according to the existing prompt/upload state rules; the attachment layout does not change backend APIs or prompt payload shape.

## Agent Workspace AI session rename composer contract

The prompt composer exposes **AI rename session** through the `+` composer tools menu. When disabled, no title-generation payload is sent. When enabled inside the tools menu, the menu shows a workspace-owned language model selector that follows the Agent model-input availability pattern (provider/model loading, enabled-model state, stale or unavailable selection warnings, and non-blocking load/error UX) without importing or depending on the canvas/node-specific `ModelInputComponent`. The selector is for normal LLM title generation and must not require `tool_calling=True`.

On send, the prompt request may include `sessionDisplayTitleGeneration: { enabled, provider, name }` only when AI rename is enabled and the selected model is currently available. Missing, stale, or unavailable model state must leave the main send button usable and simply omit the AI rename payload. The payload preserves the existing public API contract: session and run display text continue to use `title`, while display metadata remains `display_title` / `displayTitle`; no `display_name` or `displayName` API field is added.

Generated and manual title updates both flow through the existing `session.renamed` stream reducer path. The reducer/cache synchronization must update the sidebar session title, persisted run main-panel header, and right inspector Overview consistently. Manual rename always wins over AI rename, and Default Session first-send promotion preserves the stable session identity while allowing the display title to change after the run is persisted.

Requirement source: Confluence page "Agent Workspace AI Session Title Generation Requirement" (https://diagonalmatrix.atlassian.net/wiki/spaces/~607b3988852e71006cc090a3/pages/348454915/Agent+Workspace+AI+Session+Title+Generation+Requirement).

## Shared/public workspace route identity

The current `AgentWorkspacePage` UI uses shared/public workspace identity only. The backend distinguishes owner/private workspace identity from shared/public workspace identity:

- Owner/private workspace APIs use the real owned `flow_id` in `/api/v1/workspace/flows/{flow_id}/...`. Existing owner/private behavior is unchanged, but these owner/private hooks are not wired into `AgentWorkspacePage` yet.
- Shared/public workspace APIs use the public `source_flow_id` from the page URL in `/api/v1/workspace/shared/flows/{source_flow_id}/...`. The backend derives the virtual workspace persistence flow id from `current_user.id + source_flow_id`.
- The client must never send or persist the virtual flow id as authority. Do not put it in route params, mutation payloads, local storage, session storage, Zustand stores, query keys, or hidden form state as the workspace id. Client-provided virtual-flow, source-flow, user, tenant, or scope identifiers must never be treated as authorization input; the backend derives and verifies those values from the current user plus persisted run metadata.
- Shared session and run queries are isolated by the authenticated user's identity plus the public `source_flow_id`; different signed-in users opening the same public flow must not share sidebar sessions or run state.
- Anonymous/AUTO_LOGIN fallback visitors are local-only for shared persistence. If shared session list returns the explicit identity-gate response, keep the Default Session/local shells in memory, mark shared persistence unavailable for first-prompt promotion, and do not fall back to owner/private `/flows/{flow_id}` endpoints for the public source flow. Shared create-run is skipped while unavailable, so local-only visitors do not make invalid persistence calls on first prompt.
- Private, foreign, missing, or non-public source flows must navigate away or show a generic unavailable state based on the existing non-leaking backend errors; the UI should not distinguish “private but exists” from “not found.”
- Generic runtime endpoints under `/api/v1/workspace/runs/{run_id}/...` accept both owner/private real-flow runs and current-user shared/public virtual-flow runs. Shared/public detail, TopBar, messages, events, cancel, safe display-metadata patch, and branch operations are verified from the persisted run plus server-derived `current_user.id + source_flow_id`, not from any client-provided virtual namespace.
- `PATCH /api/v1/workspace/runs/{run_id}` is shared-aware for owner/private runs and current-user persisted shared/public runs, and may update only safe display metadata such as `title`, `scopeLocked` / `scope_locked`, and `pinned`. Shared/public access is verified from persisted run metadata and the server-derived virtual flow id. The UI must not send or rely on client-provided status, real `flow_id`, `created_by`, tenant authority, source-flow authority, virtual-flow authority, or user authority.
- `POST /api/v1/workspace/runs/{run_id}/branch` is supported for shared/public runs while the Branch control is exposed. The child run keeps the server-owned source provenance (`source_flow_id`) and continues to use the virtual workspace namespace derived from `current_user.id + source_flow_id`; the client must not pass or persist `virtual_flow_id` as authority. If Branch is disabled by product policy in the future, the frontend must hide or disable the control instead of calling this endpoint.
- Cross-user access to shared/public runs through generic runtime endpoints must continue to return non-leaking `404 Run not found` responses, including patch and branch attempts.

### Shared workspace request examples

#### Session list

`AgentWorkspacePage` is public/shared-only. Shared/public mode uses the source flow id from the URL and lets the backend derive the virtual namespace:

```ts
await api.get(`/api/v1/workspace/shared/flows/${sourceFlowId}/sessions`, {
  params: { limit: 20, status: ["RUNNING"] },
});
```

**Search runs and agents:** the `RunSidebar` search field calls the shared workspace session list endpoint server-side when shared persistence is available:

```http
GET /api/v1/workspace/shared/flows/{source_flow_id}/sessions?q=...
```

Status filters are sent on the same endpoint with `status` query params, for example `GET /api/v1/workspace/shared/flows/{source_flow_id}/sessions?q=agent&status=RUNNING&status=BLOCKED`. Shared persistence mode sends the complete sidebar list contract to `/api/v1/workspace/shared/flows/{source_flow_id}/sessions`: search text as `q`, selected statuses as `status`, page size as `limit`, and the next-page token as `cursor`. Query or status changes, and source flow changes, reset the cursor and discard persisted pages before refetching so stale unfiltered sessions cannot remain visible under a filtered request. Default Session remains the first sidebar item, and local New run shells are preserved while refreshes and additional cursor pages reconcile server sessions. After the initial shared session fetch maps server sessions, refresh/reload restores the last selected accessible persisted run from source-flow-scoped browser storage (`agent-workspace:selected-session:{source_flow_id}` plus `agent-workspace:selected-run:{source_flow_id}`). If the stored session/run is missing or the restored run detail is not found or not accessible, the UI clears stale run selection and falls back to Default Session. A no-match search shows the explicit empty-search state and must not render stale unfiltered sessions. Local filtering remains only as a fallback for local-only or ephemeral sessions when shared persistence is unavailable or not being used, and that local-only fallback must apply the same frontend search/status predicates.

The shared query cache key should be keyed by `sourceFlowId`, filters, search text, and authenticated-user context when available; it must not be keyed by a virtual flow id from a previous response.

#### First-run creation and binding

The local sidebar shell is created before a run exists. On first prompt submission in shared/public mode, create the shared run with only the shell identity and title; the prompt is sent once through the run message streaming endpoint after a `runId` exists:

```ts
const response = await createSharedWorkspaceRun({
  sourceFlowId,
  sessionId: selectedSession.id,
  title: selectedSession.title,
});

replaceSession(selectedSession.id, {
  runId: response.id,
  status: response.status,
  isLocalShell: false,
});

await streamWorkspaceRunMessage({
  runId: response.id,
  text: trimmedPrompt,
});
```

The returned `response.id` is the backend run id to bind to the existing local shell; the stable sidebar `sessionId` is preserved. It is not a replacement for `sourceFlowId`, and the client still uses `/shared/flows/${sourceFlowId}/...` for future shared session list, rename, delete, and create-run requests. Owner/private first-run promotion remains available on `POST /api/v1/workspace/flows/{flow_id}/runs` for a future private workspace UI with the same stable `sessionId` binding behavior; the current `AgentWorkspacePage` does not call it.

#### Rename

Owner/private session rename uses the owned flow id:

```ts
await api.patch(`/api/v1/workspace/flows/${flowId}/sessions/${sessionId}`, {
  title: nextTitle,
});
```

Shared/public session rename uses `sourceFlowId`; optimistic UI rollback should restore the previous title if the shared mutation fails or is identity-gated:

```ts
await api.patch(
  `/api/v1/workspace/shared/flows/${sourceFlowId}/sessions/${sessionId}`,
  { title: nextTitle },
);
```

#### Delete

Owner/private session delete uses the owned flow id:

```ts
await api.delete(`/api/v1/workspace/flows/${flowId}/sessions/${sessionId}`);
```

Shared/public session delete uses `sourceFlowId`; optimistic UI rollback should restore the removed row and previous selection if the shared mutation fails or is identity-gated:

```ts
await api.delete(
  `/api/v1/workspace/shared/flows/${sourceFlowId}/sessions/${sessionId}`,
);
```

Deleting Default Session keeps the stable Default Session row locally in both modes. In shared/public mode, any persisted clearing happens only inside the authenticated user's virtual namespace derived from `current_user.id + source_flow_id`.

## Phase 2: RunSidebar JAI Layout Refactor

### Sidebar anatomy

- Full-height sidebar remains the first column in the workspace row.
- Top branding block now lives in the sidebar and includes JAI logo + "Agentic Workspace" product label.
- "New run" action sits directly below branding.
- Search uses parent-wired server-side search/filter through the shared workspace session API for shared/public persisted sessions. Shared persistence sends `q`, `status`, `limit`, and `cursor` to `/api/v1/workspace/shared/flows/{source_flow_id}/sessions`; `q`/`status` changes reset the cursor and persisted pages. Local-only or ephemeral sessions keep local filtering as the fallback, and the fallback applies the same frontend search/status predicates.
- Search no-match renders the explicit empty-search state and must not show stale unfiltered shared-session results.
- Filter row is single-line, with overflow fallback.
- Run list remains scrollable (`min-h-0 flex-1 overflow-y-auto`).
- Bottom profile remains pinned at the bottom with a top border and renders the existing `CustomAccountMenu`. It shows only the account/profile icon menu trigger, must not hard-code user name, tenant, or role text, requires no workspace-specific API, and receives menu contents from the existing auth/account menu behavior.
- Loading, empty, error/retry, local-only, and cursor `Load more` states are supported by sidebar props: `isLoadingSessions`, `sessionsError`, `isLocalOnly`, `hasMoreSessions`, `isLoadingMoreSessions`, and `onLoadMoreSessions`.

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

## Phase 3: Header Hierarchy + Supporting Panels

### Header hierarchy refinement

- `WorkspaceTopBar` remains the run-context/control strip and no longer reserves logo space.
- `RunHeader` stays compact and preserves persisted-run actions (Branch, Export, menu).
- The center panel no longer renders a workspace tab strip between `RunHeader` and the conversation.

### TopBar 24-hour user usage metrics

The Agent Workspace TopBar includes two rolling-window user metrics in addition to selected-run controls and selected-run elapsed/status display:

- Total tokens used by the current user in the last 24 hours.
- Total Agent working time accumulated by the current user in the last 24 hours.

When a usage-window response is available, the TopBar usage metrics are user-scoped rolling-window aggregates and are not selected-session metrics. In the current public `AgentWorkspacePage`, the TopBar calls the shared-flow usage endpoint with the opened `sourceFlowId`, so the token pill displays the current user's Agent Workspace token usage for that public source flow's server-derived virtual namespace over the last 24 hours. The agent working-time pill displays accumulated Agent capacity time for the same current-user/shared-flow scope over the last 24 hours. The separate `/api/v1/workspace/usage/window` endpoint is the owner/private usage contract and may be used by future private/global workspace surfaces rather than the current public shared page. If shared persistence is identity-gated or the usage-window summary is absent, `WorkspaceTopBar` keeps the existing token display fallback order: selected-session token usage first, then selected-run metric text. That fallback preserves existing selected session/run token behavior and should not be treated as the rolling-window aggregate.

Display examples:

- `token 40K`
- `token 300K`
- `agent 6H:30M`

Token values use the existing compact token formatting. Agent working time uses `H:MM`; hours may exceed 24 when multiple runs execute concurrently because concurrent run intervals are summed as Agent capacity time. The pill tooltip/title clarifies that the value covers the last 24 hours. This 24-hour Agent working-time aggregate is distinct from selected-run elapsed time: selected-run elapsed belongs to the current run summary, while the usage pill is a current-user rolling-window total.

Usage-window query refresh/invalidation is triggered by `message.created`, `message.completed`, `ops.metric.updated`, `trace.event.created`, `run.status.updated`, `run.completed`, and `run.failed`. These events refresh the rolling-window usage query only as a data update; they must not convert the fallback selected-session token display into the 24-hour metric when no usage-window response is available.

### RunHeader action availability

- `RunHeader` actions are limited to Branch, Export, and More-menu mutations. They are available only when the selected sidebar item is backed by a persisted workspace run (`runId` exists and the session is not a local shell). Local prompt-ready shells do not expose Branch, Export, or More-menu mutations because there is no run-scoped backend resource to mutate or export yet.
- While the selected persisted run detail is loading, or while Branch, Export, or PATCH mutations are in flight, the header action buttons are disabled to prevent overlapping run-scoped mutations.
- The Branch action calls `POST /api/v1/workspace/runs/{run_id}/branch`; Export calls `GET /api/v1/workspace/runs/{run_id}/export`; More-menu edits call `PATCH /api/v1/workspace/runs/{run_id}`. The stop/cancel control belongs to `WorkspaceTopBar` and the chat composer, not the header.

### Center content ownership

- `RunMainPanel` no longer owns or renders center Overview, Guardrails, Evidence, Trace, Memory, or Ops tabs. Those labels must not appear as center-panel tab controls for persisted runs.
- The conversation thread is the primary center content for persisted runs and remains rendered regardless of the active workspace tab selected elsewhere.
- Supporting evidence, trace, guardrail, memory, and ops views belong to the right `RunInspectorPanel` and the bottom `TraceConsoleBar`. The center panel should not duplicate those supporting views.
- `TraceConsoleBar` remains a collapsible bottom console for timeline, raw events, guardrail, retry, latency, and debug-oriented trace views. It is driven by independent `traceConsoleTab` state and must not read from or mutate the workspace active tab.

### Timestamp display

- Conversation message timestamps are rendered in the browser's local time as `YYYY-MM-DD HH:mm:ss`. Invalid, non-date, or structurally impossible timestamp strings remain visible as their original value rather than being reformatted.

### Sidebar rename testability

- Session rename is keyboard-first and does not depend on clipboard paste. Opening rename focuses the `data-testid="workspace-session-rename-input"` textbox, direct typing updates its controlled draft value, `Enter` saves through the page-owned rename handler, and `Escape` cancels without mutating the parent session title.

### Workspace tab synchronization model

- `activeTab` remains owned by `AgentWorkspacePage` for supporting workspace surfaces.
- `AgentWorkspacePage` passes controlled tab state to supporting surfaces such as `RunInspectorPanel`; `RunMainPanel` renders the conversation independent of that state.
- `RunMainPanel` must not accept Guardrails, Evidence, Trace, Memory, or Ops inspector data props. Those diagnostics are routed to `RunInspectorPanel` or `TraceConsoleBar` only, keeping the center column conversation-only.
- Stream events must not take ownership of, reset, or infer the active workspace or trace console tab.

### Center conversation rendering contract

`RunMainPanel` treats the center conversation as a human-readable transcript, not
as a generic event viewer. The center conversation renders only:

- user-authored text;
- assistant-authored natural-language text; and
- safe error text that is already suitable for user display.

Agent Steps JSON, tool/status/debug payloads, trace payloads, raw build events,
and non-text content blocks must not be rendered as center chat bubbles. When
these records are safe to expose in raw form, they may appear only in diagnostic
surfaces such as `TraceConsoleBar` / TraceConsole or Raw Events views. Streaming
reducers may use those payloads for invalidation, status updates, and supporting
panel data, but they must not promote them into the center conversation thread.

### Stream-driven invalidation

Stream events are data-refetch signals only. Handling these flags must not reset inspector active tab, inspector/sidebar widths, trace console height/collapse state, or the center conversation layout.

| Stream event                                                                | Invalidate/refetch surfaces                                                                           |
| --------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| `trace.event.created`                                                       | Trace detail, trace summary, topbar, usage-window                                                     |
| `guardrail.check.updated`                                                   | Guardrails, run detail, topbar                                                                        |
| `approval.created` / `approval.resolved`                                    | Run detail, topbar, events                                                                            |
| `memory.entry.created`                                                      | Memory and events                                                                                     |
| `ops.metric.updated`                                                        | Ops, topbar, usage-window                                                                             |
| `run.status.updated` / `run.stage.updated` / `run.completed` / `run.failed` | Run detail, topbar; `run.status.updated`, `run.completed`, and `run.failed` also refresh usage-window |
| `message.created` / `message.completed` / `message.delta`                   | Messages/conversation; `message.created` and `message.completed` also refresh usage-window            |

### Inspector API-backed rendering contract

- Active Inspector tabs, including Overview, render only API-backed normalized data, loading, error, explicit empty state, or local-shell/no-run copy. They must not render fixed demo data, local diagnostic constants, or compatibility placeholders as active tab content.
- Trace Inspector data comes only from the run-scoped workspace APIs `/workspace/runs/{run_id}/trace/summary` and `/workspace/runs/{run_id}/trace` (served by the frontend as `GET /api/v1/workspace/runs/{run_id}/trace/summary` and `GET /api/v1/workspace/runs/{run_id}/trace`), normalized by `AgentWorkspacePage` before rendering.
- Trace timeline priority is the normalized `summary.timeline` first, then normalized `detail.rawEvents` as a fallback only when the summary timeline has no displayable rows, then the Trace empty state when neither source has displayable rows. Summary timeline rows are displayable when at least one resolved time/title/detail value exists. The UI resolves time from `time`, `timestamp`, `createdAt`, then `created_at`; title from `title`, `eventType`, `event_type`, then `actor`; and detail from `detail`, `message`, `summary`, then `status`. Backend-shaped row fields consumed by the UI are `sequence`, `event_type`, `eventType`, `actor`, `summary`, `created_at`, `createdAt`, `level`, and `status`. `level: "error" | "warning"` renders amber, success/completed statuses render green, and remaining rows render blue unless a supported `tone` is provided.
- Missing Trace handoff data and missing or empty `retryGroups` render their explicit empty states instead of static placeholders.
- Overview must not render fixed demo cards such as Snowflake or any other canned integration card unless that card is returned by the API and included in the page-owned normalized Overview data.
- Local-shell non-Overview tabs must not issue run-scoped API calls; they render local-shell/no-run copy until the shell is promoted to a persisted run with a `runId`.
- Lazy inspector sections expose the same state contract: loading skeleton, explicit empty copy, endpoint error copy, and Retry controls wired to page-owned refetch handlers. Section components render the passed state only and must not start their own run-scoped queries.
- Inspector tab attention dots are derived only by `computeInspectorTabDots` from normalized section data, endpoint errors, and action state. Child sections must not duplicate attention-dot derivation. The dot rules are Guardrails endpoint errors or warning/failed checks/events; Evidence endpoint errors, explicit empty sources, or stale freshness; Trace endpoint errors, warning/error raw events, retry groups, or completed runs with missing trace; Memory rollbackable/redacted rows or action errors; and Ops warning/failed metrics, warning signals, or action errors. No selected session and local-shell sessions suppress all warning dots.
- Composer attachments are also run-scoped. A persisted run with a `runId` enables the Attach label/input pair, where the label `htmlFor` matches the file input `id` and the input is `type="file"` with `data-testid="workspace-attachment-input"`. File selection posts multipart data to `POST /api/v1/workspace/runs/{run_id}/attachments` using fields `file`, optional `purpose`, and optional `evidence_scope_id`. A local shell without `runId` keeps Attach disabled with explanatory copy and must not call the run-scoped attachment endpoint. Attachment chips display sanitized basenames and safe response metadata only; absolute storage paths/URIs are never rendered, and failed uploads remain as a single retryable chip.

### Step 1 inspector normalized state contract

- `AgentWorkspacePage` owns all run-scoped inspector queries and normalizers.
- Active Guardrails, Evidence, Trace, Memory, and Ops sections must render only normalized server data, loading/error/empty states, or local-shell/no-run copy.
- Do not render static/local diagnostic mock constants in active inspector sections.
- If a fallback is still intentionally supported, limit it to sanitized server-derived run-detail fields and explicitly exclude `GUARDRAIL_EVENT_FEED`, `EVIDENCE_SUMMARY_METRICS`, `EVIDENCE_FRESHNESS`, `TRACE_TIMELINE_ITEMS`, `TRACE_HANDOFF_ITEMS`, `MEMORY_SAFETY_ITEMS`, and `OPS_SIGNALS`.
- `RunInspectorPanel` is a controlled renderer. It receives `run`, `sessionState`, `sections`, `tabDots`, `activeTab`, `onTabChange`, optional action/action-state groups, and width from the page; it must not own tab or width state and must not trigger run-scoped queries directly.
- Inspector section components are normalized-prop renderers. They render the data provided through the section contract and shared UI state primitives rather than reading query hooks or inferring loading/error state themselves.
- Loading uses `InspectorSectionSkeleton`; query errors use `InspectorSectionError` with the page-provided retry handler; missing API/fallback data uses `InspectorSectionEmpty`; unexecuted local shells use `InspectorLocalShellState` on non-Overview tabs; no selected session uses `InspectorNoSessionState` and no run-scoped tab body.
- Local shells may still render the Overview fallback from the local run shell so users can see prompt-ready context. Guardrails, Evidence, Trace, Memory, and Ops for local shells render “Run data will appear after first execution.” until a persisted run exists.
- This contract keeps center diagnostics out of `RunMainPanel`; Overview, Guardrails, Evidence, Trace, Memory, and Ops must remain supporting-surface tabs in the right inspector, not center conversation tabs.
- Inspector warning dots are computed before rendering from normalized server data, query errors, and action errors only; dot logic must not read DOM state or infer signals from visible UI elements. No selected session and local-shell sessions suppress every warning dot because there is no persisted run-scoped API payload to evaluate.
- Evidence warning dots treat `undefined` section data with no endpoint error as a lazy, not-yet-attempted state. Only a defined normalized evidence payload with `sourceRows.length === 0` means the endpoint returned no sources and should dot the tab. Evidence `freshnessScore` accepts both percentage values (`95`) and fractional values (`0.95`); fractional `0–1` values normalize to percentage scale before stale-threshold checks and freshness bar display.
- Guardrails summary cards use explicit API `summary.passed`, `summary.total`, and `summary.status` only when valid. If summary fields are absent or invalid in partial payloads, derive passed/total/status from normalized checks and events so the inspector still reports useful state.
- Memory ledger rows render the memory key plus the safe display value (`key = safeValue`) when a value exists. If `redactedValue` is present, it is the only value eligible for display; raw `value` must never be rendered, exported into visible labels, or used as a fallback for redacted rows.
- Ops partial responses normalize missing metric, signal, latency, regression, and timestamp fields into empty/default inspector sections. Partial payloads should show the relevant empty states instead of crashing or inventing mock diagnostics.

### Trace Inspector API contract and warning states

- The right-side Trace Inspector uses two run-scoped endpoints owned by `AgentWorkspacePage`:
  - Trace summary: `GET /api/v1/workspace/runs/{run_id}/trace/summary`, queried with `useGetWorkspaceRunTraceSummary` and cached under `["useGetWorkspaceRunTraceSummary", runId]`.
  - Trace detail: `GET /api/v1/workspace/runs/{run_id}/trace`, queried with `useGetWorkspaceRunTrace` and cached under `["useGetWorkspaceRunTrace", runId]`.
- The summary endpoint is the source of truth for the Trace Inspector stage timeline and handoff verification rows. `summary.timeline` renders first; when it is empty, the inspector falls back to detail `rawEvents`; only when neither source has displayable rows should it show `No trace events are available for this run yet.`
- `summary.handoff` normalizes into handoff rows. No static `TRACE_TIMELINE_ITEMS` or `TRACE_HANDOFF_ITEMS` placeholders are allowed in the inspector; absent summary handoff data renders `No handoff verification rows recorded.`
- Retry groups are detail data. `detail.retryGroups` renders the Retry groups card, and an empty array renders `No retry groups recorded.`
- A `trace.event.created` SSE event must invalidate and, for the selected run, refetch trace detail (`useGetWorkspaceRunTrace`), trace summary (`useGetWorkspaceRunTraceSummary`), and topbar summary (`useGetWorkspaceRunTopBar`) without resetting page-owned `activeTab`, bottom-console tab state, collapse state, or resized trace-console height.
- Trace warning-dot rules are normalized-data-only. Suppress all inspector warning dots for no selected session and local-shell sessions because there is no persisted run-scoped endpoint to evaluate yet. Mark the Trace inspector tab when either trace endpoint errors, any detail raw event has `level: "warning"` or `level: "error"`, any retry group exists, unavailable markers appear on raw events/retry groups, or a completed persisted run has unexpectedly unavailable trace data (no summary timeline, no detail raw events, no trace lanes/segments, and no aggregate fallback trace events). Lazy absence is not endpoint emptiness: completed-run missing-trace evaluation starts only after trace summary/detail data or errors have been attempted. Trace dots are independent of the active inspector tab, so a warning/error/retry dot persists after switching away from Trace.
- Audit Replay remains visible but disabled because the backend replay mutation contract is not finalized. The disabled button must expose the reason (`The backend replay mutation contract is not finalized.`), must not call a mutation, and must remain disabled even if summary data includes replay-related availability flags until the backend contract is finalized.

### No static diagnostic mock data in active Inspector rendering

Active `RunInspectorPanel` rendering must use only normalized API-backed props assembled by `AgentWorkspacePage`. Production Inspector code must not import, define, or render static diagnostic mock constants as active fallback content. Old production constants such as `GUARDRAIL_EVENT_FEED`, `EVIDENCE_SUMMARY_METRICS`, `EVIDENCE_FRESHNESS`, `TRACE_TIMELINE_ITEMS`, `TRACE_HANDOFF_ITEMS`, `MEMORY_SAFETY_ITEMS`, and `OPS_SIGNALS` may exist only as clearly named `TEST_*` fixtures in test-only files when a test needs deterministic sample diagnostics.

### Server-backed inspector behavior

- `AgentWorkspacePage` is the only owner of server-backed inspector orchestration. It owns selected session/run state, `activeTab`, run-detail/tab queries, inspector action mutations, stream-driven invalidation, page-level retry handlers, and tab warning-dot computation before passing data into the inspector tree.
- `RunInspectorPanel` and its child sections receive normalized props only. They render loading, error, empty, local-shell, and action states from the page-provided section contract and must not start run-scoped queries, invoke run-scoped mutations, compute server fallback data, or infer retry behavior locally.
- A local shell or any selected item without a persisted `runId` must keep run-scoped APIs disabled. Overview may render local-shell context, but Guardrails, Evidence, Trace, Memory, Ops, and action controls that require a persisted run must remain in explicit non-run states until promotion returns a server `runId`. The page-level `sessionState === "persisted-run"` gate is part of every Inspector tab-query enabled condition.
- Run-scoped tab queries must be page-owned and lazily enabled by `activeTab`: Guardrails only on `guardrails`; Evidence only on `evidence`; Memory only on `memory`; Ops only on `ops`; Trace enables both trace summary and trace detail together only on `trace`. Overview must not trigger non-overview tab queries. Individual workspace query hooks receive the selected `runId`; they must not inspect or derive enablement from center-panel state or component-local tab state.
- Non-overview warning dots must come from `computeInspectorTabDots` using normalized server data and normalized action state only. Dots must not be derived from mock/demo data, component-local heuristics, unnormalized query responses, or center-conversation state.
- Stream refetches must invalidate or refresh only the affected run-scoped query keys for the event domain, such as messages, run detail, trace, trace summary, guardrails, memory, or ops. Memory rollback and memory-entry event handling are targeted refreshes only: they must refresh the memory/run-detail/run-event data needed for the updated memory ledger and audit trail without resetting `activeTab`, inspector width, or the centered conversation layout while server data refreshes.

#### Ops inspector contract

- The right `RunInspectorPanel` Ops tab reads run-scoped operations data from `GET /api/v1/workspace/runs/{run_id}/ops` through `AgentWorkspacePage` normalized props. Static `OPS_SIGNALS` demo data must not render in the active Ops inspector.
- `AgentWorkspacePage` owns Ops query enablement, normalization, stream invalidation, retry behavior, and warning-dot computation before passing normalized Ops section props into the inspector. Ops warning dots are computed centrally in `AgentWorkspacePage` through `computeInspectorTabDots`, never inside Ops section renderers.
- A local shell or any selected item missing a persisted `runId` must not issue run-scoped Ops API requests. The Ops inspector must show explicit local-shell copy for unexecuted local shells and explicit empty/non-run copy for missing-run selections instead of loading, fallback demo content, or silent blanks.
- Ops summary cards map `summary.retryCount`, `summary.spikeCount`, `summary.eventCount`, and `summary.budgetUsedLabel` from the Ops API response.
- Evaluation metric rows map `opsEvalMetrics[].id`, `opsEvalMetrics[].name`, `opsEvalMetrics[].score`, `opsEvalMetrics[].threshold`, and `opsEvalMetrics[].status`.
- Signal rows map `opsSignals[].id`, `opsSignals[].label`, `opsSignals[].value`, and `opsSignals[].tone`.
- Latency chart samples map `latencySamples[].timestamp`, `latencySamples[].p50Ms`, and `latencySamples[].p95Ms`.
- Regression watch maps `regressionWatch.openCount`, `regressionWatch.label`, and `regressionWatch.trendPoints`.
- The inspector maps and displays `computedAt` as the Ops data freshness timestamp when present.
- Missing ops arrays render explicit empty copy for that card instead of fallback demo metrics. Partial `/ops` payloads from older mocks or compatible server responses are tolerated by normalizing absent `summary`, `items`, `opsEvalMetrics`, `opsSignals`, `latencySamples`, and `regressionWatch` fields to safe empty/default states rather than crashing the workspace render.

#### Memory inspector contract

- The right `RunInspectorPanel` Memory tab uses `GET /api/v1/workspace/runs/{run_id}/memory` for persisted run-scoped memory data.
- `AgentWorkspacePage` owns Memory query enablement, retry behavior, normalization, stream invalidation, action/export/rollback state, and warning-dot computation before passing normalized Memory section props into the inspector.
- A local shell or any selected item missing a persisted `runId` disables the Memory API and shows explicit non-run copy instead of loading or fallback demo content.
- Memory ledger rows map `scope`, `operation`, `key`, safe display value, `reason`, `expiry`/`expiresAt`, `rollbackAllowed`, `createdAt`, and `traceEventId` from the API items. The visible row label includes the sanitized key plus safe value (`key = value`); if the safe value is absent, the row displays the key by itself. When `redactedValue` is present, it suppresses raw `value` everywhere in the display and becomes the only value text rendered.
- `redactedValue` always takes precedence over `value`; raw `value` must not display when `redactedValue` exists.
- Invalid scopes render as an `unknown` badge rather than displaying unsupported backend strings.
- The safety summary derives writes count, redacted count, rollbackable count, and tenant/session/user scope counts from API items.
- Static `MEMORY_SAFETY_ITEMS` demo data must not render in the active Memory inspector.
- The Memory warning dot appears for rollbackable rows, redacted/restricted rows, endpoint error, or memory action error.
- Memory rollback uses `POST /api/v1/workspace/runs/{run_id}/memory/{memory_entry_id}/rollback` with body `{ reason: string }`. The frontend must send a non-empty inspector rollback reason, and success refreshes memory, run detail, and run events data without changing the inspector tab, inspector width, or center conversation layout.
- Memory export uses `GET /api/v1/workspace/runs/{run_id}/memory/export?format=json`. The browser download filename is `workspace-run-{runId}-memory.json`; the response is sanitized JSON, and the frontend must not attempt to restore or infer redacted values.

#### Guardrails inspector contract

- The right `RunInspectorPanel` Guardrails tab uses `GET /api/v1/workspace/runs/{run_id}/guardrails` for persisted run-scoped data.
- `AgentWorkspacePage` normalizes Guardrails summary, checks, and events before rendering the inspector section. Guardrails summary fields use valid API `summary.passed`, `summary.total`, and `summary.status` values when present; missing or invalid fields are derived from normalized checks/events so partial or empty API summaries do not display misleading `0/N` counts.
- Local shells and selected items missing a persisted `runId` must not call run-scoped APIs and must show `Run data will appear after first execution.`
- Empty Guardrails API data renders `No guardrail checks or events yet`.
- Static `GUARDRAIL_EVENT_FEED` demo data must not render in the active inspector.
- Guardrail warning dots are computed from normalized checks, events, and error state in `AgentWorkspacePage`.

#### Evidence inspector contract

- The right `RunInspectorPanel` Evidence tab uses `GET /api/v1/workspace/runs/{run_id}/evidence` for persisted run-scoped evidence data.
- `AgentWorkspacePage` owns Evidence query enablement and normalization. The Evidence query is enabled only for persisted runs when `activeTab === "evidence"`; the inspector section receives normalized props and must not start run-scoped queries or normalize endpoint responses locally.
- Evidence normalization prefers `evidenceSources` over legacy-compatible `sources` when both fields are present. `sources` may be used only as a fallback when `evidenceSources` is absent or empty.
- A source with `nameRedacted === true` displays `Redacted source` and must never display, leak, or use the original source name in visible Evidence inspector UI.
- `confidence === null` displays `—` and stays absent from low-confidence warning-dot comparisons; only numeric confidence values below the page-owned threshold count as low confidence. `freshness === null` displays `—` when no computed freshness score or textual freshness fallback is available.
- Source type normalization maps backend/source metadata into the display buckets `table`, `query`, `document`, `api`, or `unknown`. Unrecognized, missing, or empty source types normalize to `unknown` rather than rendering raw backend strings.
- Freshness bars use source metadata freshness scores when available. Backend freshness scores may arrive on either a 0–1 or 0–100 scale; Evidence normalization converts both forms to the frontend's 0–100 display and warning-dot scale before rendering bars or comparing stale thresholds.
- When freshness scores cannot be computed, the Evidence inspector uses textual freshness fallback from source metadata or normalized endpoint text. If neither a score nor text is available, freshness displays `—`.
- Evidence warning dots are computed in `AgentWorkspacePage` from normalized Evidence API state only. The dot is shown when the Evidence query errors, when the endpoint returns no normalized sources, when numeric top-level or source confidence is below the page-owned threshold, when normalized freshness is stale, or when a redacted/restricted source requires attention; it is not shown for loading state, mock/demo data, unnormalized endpoint responses, or null confidence values rendered as `—`.

## Server-backed RunInspectorPanel maintenance guide

This guide is the maintainer-facing quick reference for the server-backed `RunInspectorPanel` contract. Keep `AgentWorkspacePage` as the orchestration owner and keep `RunInspectorPanel` plus its tab bodies as controlled renderers that consume normalized props only.

### API mapping

| Inspector tab | Server API contract                                                                                                                                                         |
| ------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Overview      | `GET /api/v1/workspace/runs/{run_id}`                                                                                                                                       |
| Guardrails    | `GET /api/v1/workspace/runs/{run_id}/guardrails`                                                                                                                            |
| Evidence      | `GET /api/v1/workspace/runs/{run_id}/evidence`                                                                                                                              |
| Trace         | `GET /api/v1/workspace/runs/{run_id}/trace/summary` and `GET /api/v1/workspace/runs/{run_id}/trace`                                                                         |
| Memory        | `GET /api/v1/workspace/runs/{run_id}/memory`, `GET /api/v1/workspace/runs/{run_id}/memory/export`, `POST /api/v1/workspace/runs/{run_id}/memory/{memory_entry_id}/rollback` |
| Ops           | `GET /api/v1/workspace/runs/{run_id}/ops`                                                                                                                                   |

### State behavior

| State                           | Required behavior                                                                                                                                                                                                                                                  |
| ------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| No selected session             | Render the no-session inspector state. Do not mount run-scoped tab bodies, issue run-scoped API requests, or expose run-scoped action controls.                                                                                                                    |
| Local shell with no `runId`     | Overview may show prompt-ready local context. Guardrails, Evidence, Trace, Memory, and Ops show explicit local-shell/non-run copy, and run-scoped retry, rollback, export, replay, or mutation controls stay hidden or disabled.                                   |
| Persisted run loading           | Page-owned run detail and active-tab queries may load for the selected `runId`; preserve the selected inspector tab, inspector width, center conversation layout, and any trace-console layout state while showing loading only in affected server-backed content. |
| Persisted run error             | Render page-provided section error UI and retry handlers for the affected server-backed content. Errors must not remount the center conversation, reset the selected inspector tab, or replace normalized error state with local component heuristics.             |
| Persisted run empty data        | Render explicit empty copy for the affected tab, such as no guardrails, no evidence sources, no trace rows, no memory ledger rows, or no ops metrics. Empty API data must not fall back to static diagnostic demo data.                                            |
| Persisted run populated data    | Render normalized API-backed data from `AgentWorkspacePage`; child sections do not query, mutate, derive enablement, compute warning dots, or normalize raw endpoint responses locally.                                                                            |
| Action in-flight / action error | Keep the current tab body mounted and visible while showing page-owned pending/error state for the action. Action errors remain section/action-scoped and must not clear existing data, reset layout, or retab the inspector.                                      |

### Action side effects

| Action                                                           | Required side effects                                                                                                                                                                                                                                                                                                |
| ---------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Retry tab query                                                  | Invoke the page-provided retry/refetch handler for the active tab domain only. Retrying one tab must not reset `activeTab`, inspector width, center conversation layout, `traceConsoleTab`, or trace console layout state.                                                                                           |
| Memory rollback                                                  | Call `POST /api/v1/workspace/runs/{run_id}/memory/{memory_entry_id}/rollback` with a non-empty `{ reason: string }` body, then refresh memory, run detail, and run event/audit data needed to show the updated ledger. Do not select another tab or alter inspector/center layout.                                   |
| Memory export                                                    | Call `GET /api/v1/workspace/runs/{run_id}/memory/export?format=json` and download the sanitized JSON payload as `workspace-run-{runId}-memory.json`. Export success must not invalidate, mutate, select, or reset session, run, inspector, memory, or conversation state; export errors remain Memory action errors. |
| Trace replay hidden/disabled until real mutation contract exists | Keep Audit Replay hidden or disabled until the backend replay mutation contract exists. A disabled replay affordance must explain that the backend replay mutation contract is not finalized and must not call any mutation.                                                                                         |
| Stream refetch behavior                                          | Stream events only invalidate/refetch their target query domains. Refetching must preserve `activeTab`, inspector width, `traceConsoleTab`, trace console collapse/height/layout state, and center conversation layout.                                                                                              |

### Warning dot rules

| Tab                   | Dot rule                                                                                                                                                                                                                        |
| --------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Overview              | Overview never gets non-overview warning dot logic. It must not show dots derived from Guardrails, Evidence, Trace, Memory, Ops, action errors, or stream-derived diagnostics.                                                  |
| Guardrails            | Source is normalized Guardrails API/error state, including failed or attention-requiring checks/events. No static demo data or child-section-local heuristic may create the dot.                                                |
| Evidence              | Source is normalized Evidence API/error state, including absent normalized sources, low numeric confidence, stale freshness, and redacted/restricted sources. Null confidence rendered as `—` does not count as low confidence. |
| Trace                 | Source is normalized Trace summary/detail API state, including trace endpoint errors, warning/error raw events, retry groups, unavailable markers, or unexpectedly unavailable trace data for completed persisted runs.         |
| Memory                | Source is normalized Memory API/action state, including rollbackable entries, redacted/restricted rows, endpoint errors, and memory action errors.                                                                              |
| Ops                   | Source is normalized Ops API/error state, including attention-tone signals, threshold misses, regression/spike indicators, stale/missing expected metrics, or endpoint errors.                                                  |
| All non-overview tabs | All non-overview dots are computed by `AgentWorkspacePage` / `computeInspectorTabDots`; tab bodies and `RunInspectorPanel` must only render the computed result.                                                                |

### Stream invalidation

| Stream event                               | Invalidation/refetch target                                                                                                                                                                                                                               |
| ------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `trace.event.created`                      | Trace detail, trace summary, run detail/topbar, and run events when they are relevant to the selected run.                                                                                                                                                |
| `guardrail.check.updated`                  | Guardrails, run detail/topbar, and run events when they are relevant to the selected run.                                                                                                                                                                 |
| `memory.entry.created`                     | Memory, run detail, and run events/audit data when they are relevant to the selected run.                                                                                                                                                                 |
| `ops.metric.updated`                       | Ops and run detail/topbar when they are relevant to the selected run.                                                                                                                                                                                     |
| Approval/run/message events where relevant | Approval events refresh approval/run-detail/topbar/event data; run status or stage events refresh run detail/topbar/session chrome; message created/completed/delta events refresh or append conversation/message data only for the relevant run/session. |

Stream invalidation must not reset `activeTab`, inspector width, `traceConsoleTab`, trace console collapse state, trace console height/layout, or center conversation layout.

### Testing policy

| Check                              | Command / policy                                                                                                                                                                                                                                                   |
| ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Targeted inspector/page tests      | `cd src/frontend && npm run test -- src/pages/AgentWorkspacePage`                                                                                                                                                                                                  |
| Frontend type check                | `cd src/frontend && npm run type-check`                                                                                                                                                                                                                            |
| Known unrelated repo-wide failures | Known unrelated repo-wide failures must be recorded with exact representative files/messages and must not replace targeted test execution. Run and report the targeted command even when broader suites or repo-wide type checks have existing unrelated failures. |

### Step 12 RunInspectorPanel integration and accessibility validation

This Step 12 checklist is the acceptance contract for wiring the server-backed `RunInspectorPanel` into `AgentWorkspacePage` and validating that the inspector remains accessible while preserving the conversation-first workspace layout.

#### Selection and persisted-run loading

- [x] **No selected session:** When no sidebar session is selected, the inspector renders `InspectorNoSessionState`; Guardrails, Evidence, Trace, Memory, Ops, and run-scoped action controls do not mount query-driven tab bodies or issue run-scoped API requests.
- [x] **Local shell without `runId`:** A prompt-ready local shell can render Overview context, but Guardrails, Evidence, Trace, Memory, and Ops render the explicit non-run/local-shell state (`Run data will appear after first execution.`) and keep retry, rollback, export, replay, and other run-scoped controls disabled or hidden according to their contracts.
- [x] **Persisted run detail loading:** Selecting a persisted run with a `runId` starts the run-detail load through page-owned query state. While the detail is loading, the inspector preserves the currently selected inspector tab and width, renders loading state only for the affected server-backed content, and leaves the center conversation column mounted.

#### Inspector tab states by domain

Validate the full loading/error/retry/empty/success matrix for each server-backed inspector domain. Each state must come from the normalized section contract assembled by `AgentWorkspacePage`, not from child-section query hooks or static diagnostic fixtures.

- [x] **Guardrails:** loading skeleton, endpoint error, Retry button invoking the page-provided guardrails retry handler, explicit empty copy (`No guardrail checks or events yet`), and successful rendering of normalized summary/check/event data.
- [x] **Evidence:** loading skeleton, endpoint error, Retry button invoking the page-provided evidence retry handler, explicit empty/no-source copy, and successful rendering of normalized sources, confidence, freshness, redaction, and source-type display data.
- [x] **Trace:** loading skeleton covering both summary and detail, endpoint error for either trace endpoint, Retry button invoking the page-provided trace retry handler, explicit empty timeline/handoff/retry copy, and successful rendering of normalized timeline, handoff, raw-event fallback, and retry-group data.
- [x] **Memory:** loading skeleton, endpoint error, Retry button invoking the page-provided memory retry handler, explicit empty ledger/safety copy, and successful rendering of normalized ledger, safety summary, redaction, rollback eligibility, and trace-event references.
- [x] **Ops:** loading skeleton, endpoint error, Retry button invoking the page-provided ops retry handler, explicit empty metrics/signals/latency/regression-watch copy, and successful rendering of normalized summary cards, eval metrics, signals, latency samples, regression watch, and freshness timestamp.

#### Layout preservation and tab synchronization

- [x] **Inspector tab switching preserves center conversation:** Switching among Guardrails, Evidence, Trace, Memory, and Ops changes only the controlled inspector tab body; it must not replace, remount unnecessarily, scroll-reset, or retab the center `RunMainPanel` conversation.
- [x] **Warning dots across all server-backed tabs:** `computeInspectorTabDots` supplies warning dots for Guardrails, Evidence, Trace, Memory, and Ops from normalized query/action state only. Dots must not appear for local shells, no selected session, static mock data, loading-only state, or child-section-local heuristics.
- [x] **Stream invalidation preserves workspace layout:** `trace.event.created`, `guardrail.check.updated`, `memory.entry.created`, `ops.metric.updated`, approval, message, and run status/stage stream events invalidate or refetch only their target query domains. They must preserve the inspector active tab, inspector width, and center conversation layout, including the centered conversation column and current conversation scroll contract.

#### Memory actions and disabled Trace Replay

- [x] **Memory rollback success:** A successful rollback refreshes memory, run detail, and run events/audit data; it keeps the Memory tab selected when it was active and preserves inspector width plus center conversation layout.
- [x] **Memory rollback error:** Rollback failures render a Memory section-level action error without clearing the current ledger, switching tabs, changing width, or moving the center conversation.
- [x] **Memory rollback in-flight disabled state:** While rollback is in flight, rollback buttons for affected rows expose disabled/busy state and prevent duplicate submissions; other run-scoped Memory actions must follow the page-owned action-state contract.
- [x] **Memory export success:** A successful export downloads sanitized JSON as `workspace-run-{runId}-memory.json` without invalidating, selecting, refetching, or mutating sessions, run detail, memory rows, messages, tabs, inspector width, or local shell state.
- [x] **Memory export error:** Export failures render a Memory section-level action error while keeping the current ledger visible and preserving active tab, width, and center conversation layout.
- [x] **Memory export in-flight disabled state:** While export is in flight, the export action exposes disabled/busy state and prevents overlapping downloads.
- [x] **Disabled Trace Replay contract:** Trace Replay remains visible but disabled until the backend replay mutation contract is finalized; it exposes the reason (`The backend replay mutation contract is not finalized.`), does not call a mutation, and remains disabled regardless of trace-summary replay availability hints.

#### Accessibility validation

- [x] **Inspector tabs:** Inspector tabs use an accessible tablist/tab/panel relationship with stable ids, `role="tablist"`, `role="tab"`, `role="tabpanel"`, accurate `aria-selected`, `aria-controls`, and `aria-labelledby`; native button keyboard activation changes only the inspector tab without moving focus into the center conversation.
- [x] **Retry buttons:** Every Retry button has an accessible name, remains keyboard reachable in error state, invokes only the page-owned retry handler for that rendered section, and does not steal focus from the active tab after successful refetch.
- [x] **Memory action buttons:** Rollback and export controls expose descriptive accessible names, disabled/busy state during in-flight mutations, visible section-level action errors, and do not rely on color alone to communicate availability or failure.
- [x] **Disabled replay:** The disabled Trace Replay control exposes its disabled state and reason to assistive technology through visible helper text and/or `aria-describedby`, remains non-invokable by keyboard and pointer activation, and does not masquerade as an enabled replay action.
- [x] **Loading focus behavior:** Loading and refetch states must not automatically move focus, close the inspector, change the active tab, or jump focus to skeletons/spinners. Existing focus remains stable unless the user explicitly tabs into newly loaded controls; visible status/error copy stays inside the active section instead of forcing focus.

#### Validation results on 2026-06-09

- `cd src/frontend && npm run test -- src/pages/AgentWorkspacePage` passed with `27` suites and `521` tests. This is the focused Agent Workspace integration/component coverage for the Step 12 Inspector paths, including no-session/local-shell states, persisted-run loading, API-backed tab states, warning dots, stream invalidation, Memory rollback/export, disabled Trace Replay, and Inspector accessibility assertions.
- `cd src/frontend && npm run test -- src/controllers/API/queries/workspace` passed with `3` suites and `54` tests. This covers the workspace query and mutation hooks that the page-owned Inspector orchestration calls.
- `cd src/frontend && npm run build` passed. Vite completed the production build and emitted only existing bundle/configuration warnings: mixed-unit Tailwind `screens`, modules that are both statically and dynamically imported, and chunks larger than `500 kB` after minification.
- `cd src/frontend && npm run lint` remains blocked by repository-wide Biome diagnostics outside the Step 12 Inspector scope. Representative failures from the 2026-06-09 run include `src/CustomNodes/GenericNode/components/NodeDescription/index.tsx:194 lint/a11y/noStaticElementInteractions`, `tests/utils/select-anthropic-model.ts:20 lint/suspicious/noConsole`, `tests/utils/select-gpt-model.ts:20 lint/suspicious/noConsole`, `tests/utils/upload-file.ts:50 lint/correctness/noUnusedVariables`, and existing `noExplicitAny` diagnostics in GenericNode/ListSelection files.
- `cd src/frontend && npm run type-check` remains blocked by repository-wide TypeScript diagnostics outside the Step 12 Inspector scope. Representative failures from the 2026-06-09 run include `src/CustomNodes/GenericNode/__tests__/restore-dismissed-node.test.tsx:292 TS2739`, `src/CustomNodes/GenericNode/components/NodeDialogComponent/index.tsx:256 TS2739`, `src/CustomNodes/GenericNode/components/NodeInputField/index.tsx:190 TS2741`, and `src/CustomNodes/GenericNode/components/outputModal/index.tsx:35 TS2339`. The Step 12 test fixture type guard in `trace-console-inspector.test.tsx` was tightened during review so the Agent Workspace test file no longer contributes to the repository-wide type-check failure list.

### Step 3 normalized Raw events console data loading

- Workspace run query hooks no longer enforce center `RunMainPanel` tabs. Callers own `options.enabled` and must pass an enabled condition that matches the supporting surface they are rendering.
- Supporting panel data loading is keyed to the controlled workspace tab owner outside the center conversation. Evidence, trace, guardrail, memory, and ops queries should be enabled by the inspector or console surface that needs them, not by center MainPanel tab controls.
- Bottom-console data loading is driven by the page-owned `traceConsoleTab` and expanded state. While the console is expanded, Timeline, Raw events, and Retries all enable the trace query. Raw events additionally enables the normalized run-events query so the Raw tab can prefer `/events` and still fall back to `/trace.rawEvents`; Guardrails enables guardrails data; Retries also enables ops data.
- Raw events data uses this fallback priority for the bottom Trace Console Raw events tab: `/events -> /trace.rawEvents -> selected run detail traceEvents -> chrome run traceEvents`. Events-query errors remain local to the Raw events tab and show retry UI instead of being mixed with the main Trace tab error state.
- The frontend workspace events hook exposes an `eventType` parameter, but the HTTP request sends that value as backend query parameter `type` rather than `eventType`.
- Raw event response parsing is compatibility-oriented: clients must accept either `events[]` or `items[]` arrays on the events endpoint response and normalize both shapes into the same display-safe event rows.
- Collapsing the Trace Console disables all console-specific trace, normalized-events, guardrails, and ops queries, even if the last selected bottom-console tab would otherwise need those domains.
- `traceConsoleRun` is a page-layer bottom-console display model that merges selected-run chrome with the query data needed by the active console view. It is for `TraceConsoleBar` presentation only.
- Bottom Guardrails uses `/guardrails` query data when available, then falls back to run detail `guardrails`, `guardrailChecks`, and `guardrailEvents`. It must not render hard-coded fake cards; absent data renders loading, error/retry, or explicit empty states.
- The bottom **Retries / latency** console uses `/ops.latencySamples` as the latency source. Retry groups come from `/trace.retryGroups` and are normalized into `TraceState.retryGroups` on the display run. Retry/latency metrics merge ops summary/items, normalized events, retry groups, and run detail fallback so the tab remains data-backed across compatible response shapes.
- `traceConsoleRun` is independent from inspector/query display models. The bottom Retries console may read trace-domain retry groups and ops-domain latency samples without moving those supporting views back into the center conversation panel.
- Review validation on 2026-06-07 confirmed the focused Agent Workspace page and workspace query hook tests cover caller-owned query enabling for supporting workspace tabs, bottom-console tabs, and collapsed-console disabled states.

#### TraceConsoleBar Confluence sync status

- The final normalized frontend contract for TraceConsoleBar is maintained in this repository at `docs/jai/agent-workspace-ui-layout.md`.
- As of 2026-06-07, the local contract is semantically aligned with the intended Confluence body for these TraceConsoleBar points: parent-owned `traceConsoleTab`, page-visible `traceCollapsed`, console-specific query enabling, `traceConsoleRun` as a merge-only bottom-console display model, Raw events / Guardrails / Retries latency source priorities, and stream invariants that preserve console tab, collapsed state, and persisted height.
- If the Confluence connector cannot update the page body directly, the PR description must record that the Confluence footer comment was added, that the body still needs maintainer synchronization, and that this repository document is the final normalized frontend contract location.

### Agent Workspace run stream state ownership

- `AgentWorkspacePage` is the state owner for workspace run selection and layout state. It owns the active `runId`, the selected sidebar session, `workspaceRunsById`, `activeTab`, `traceConsoleTab`, `traceCollapsed`, sidebar width, inspector width, trace console height, and the stream reducer integration that consumes run SSE events.
- `AgentWorkspacePage` keeps `activeTab` controlled for supporting surfaces such as `RunInspectorPanel`; `RunMainPanel` renders the conversation regardless of `activeTab`. Stream events must not take ownership of, reset, or infer the active workspace or trace console tab.
- The stream hook accepts both named SSE frames (for example `event: run.status.updated`) and default `message` frames whose JSON envelope carries a canonical `type`, `event`, or `eventType`; both paths enter the same reducer so backend transport formatting does not split state ownership.
- The stream reducer is intentionally limited to canonicalizing SSE events into display-state deltas and refetch signals. It may update run/session display state, append complete streamed messages, append deduplicated display-safe trace events, and request invalidation/refetch of run-scoped queries.
- The stream reducer must not own `traceConsoleTab`, `traceCollapsed`, or `traceHeight`. `traceConsoleTab` and `traceCollapsed` are page-owned Trace Console UI state, while `traceHeight` remains page-owned resizable UI state persisted through the page's resizable-panel storage. Stream-fed trace changes must preserve all three values. Because `traceCollapsed` is visible at the page layer, page-owned trace-console queries can use it for console-specific query enabling without coupling that decision to center MainPanel tabs.
- Stream event reducers for `trace.event.created`, `guardrail.check.updated`, and `ops.metric.updated` refresh or append data only. They must not change layout state, including `traceConsoleTab`, `traceCollapsed`, or `traceHeight`.
- Unknown, malformed, or stale events are ignored by the page integration. A stale event is an event with a `runId` different from the currently selected `runId`; the reducer can parse it, but the page must not let it mutate the active workspace view.

#### Canonical reducer event groups

| Group             | Canonical event names                                                                   | High-level effect                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| ----------------- | --------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Run status/stage  | `run.created`, `run.status.updated`, `run.stage.updated`, `run.completed`, `run.failed` | Refetch run detail and topbar. Status-bearing events also update `workspaceRunsById[runId].status` and the matching sidebar session status; terminal shorthand events map to `COMPLETED` or `FAILED` when no explicit status is present. Soft-cancel uses `run.failed` with `payload.cancelled === true`, so reducers do not need a separate `run.cancelled` event; the direct cancel mutation also invalidates messages, trace, trace summary, guardrails, and ops so the UI remains fresh if SSE delivery lags. |
| Messages          | `message.created`, `message.completed`, `message.delta`                                 | Message created/completed events append complete streamed messages to the run message query cache when the payload includes the full display message shape, then invalidate/refetch the run message list so the persisted transcript remains authoritative; delta events update conversation stream cache only.                                                                                                                                                                                                   |
| Trace             | `trace.event.created`                                                                   | Append a deduplicated display-safe trace event to `workspaceRunsById[runId].traceEvents`, then invalidate/refetch trace detail, trace summary, and topbar queries. This updates trace content only; it does not collapse, expand, resize the trace console, or change the active inspector tab.                                                                                                                                                                                                                   |
| Guardrails        | `guardrail.check.updated`                                                               | Invalidate/refetch guardrail query data, run detail, and topbar so guardrail summaries, checks, and header display derived from server aggregates stay current.                                                                                                                                                                                                                                                                                                                                                   |
| Approvals         | `approval.created`, `approval.resolved`                                                 | Invalidate/refetch run detail, topbar, and the raw events timeline so approval cards, blocked-state display, derived status/stage fields, and event feed refresh from the server-authoritative aggregate.                                                                                                                                                                                                                                                                                                         |
| Memory            | `memory.entry.created`                                                                  | Invalidate/refetch memory and raw events timeline queries so the memory ledger and event feed reflect newly written or rollback entries. Run detail is intentionally not refetched because memory entries do not update summary/attention state in the current contract.                                                                                                                                                                                                                                          |
| Ops               | `ops.metric.updated`                                                                    | Invalidate/refetch the run ops and topbar queries so metrics, eval results, signals, latency samples, regression-watch display, and header aggregates refresh together.                                                                                                                                                                                                                                                                                                                                           |
| Session lifecycle | `session.promoted`, `session.renamed`, `session.deleted`, `session.archived`            | Reconcile a complete streamed session into the sidebar when present, remove deleted/archived sessions from display, and refetch the shared session list as the server-authoritative sidebar source.                                                                                                                                                                                                                                                                                                               |

### Tests added

- Added `src/frontend/src/pages/AgentWorkspacePage/__tests__/workspace-layout.test.tsx` to cover:
  - top-bar context rendering (including stage chips and approvals/notifications),
  - run-header key controls and compact structure,
  - synchronized supporting workspace tab state without moving tabs into the center MainPanel.

### Commands run and results

- `cd src/frontend && npm run lint` ⚠️ failed with repository-wide lint violations outside `AgentWorkspacePage`; representative current diagnostics include `NodeDescription/index.tsx:194 lint/a11y/noStaticElementInteractions`, Playwright utility `noConsole`, and GenericNode/ListSelection `noExplicitAny` findings.
- `cd src/frontend && npm run type-check` ⚠️ command script includes `vite` after `tsc` and does not terminate in this non-interactive check workflow.
- `cd src/frontend && npm run test -- src/pages/AgentWorkspacePage/__tests__/workspace-layout.test.tsx src/pages/AgentWorkspacePage/__tests__/index.test.tsx` ✅ passed.
- `cd src/frontend && npm run build` ✅ passed.

## Phase 4: Conversation Column + Composer + Result Card

### Main conversation column strategy

- `WorkspaceConversationThread` keeps the outer scroll contract (`flex-1 min-h-0 overflow-y-auto`).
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

### Conversation transcript data strategy

- `WorkspaceConversationThread` is driven by `GET /api/v1/workspace/runs/{run_id}/messages`.
- `WorkspaceRunMessageListResponse.items` is the chat timeline source of truth.
- Event-derived updates may remain optimistic/transient until the messages query refetches.
- `run.events` are for audit/trace/debug, not the primary chat transcript.
- Empty messages can display planning/context cards from `run.plan` and `run.toolChoices`.

### Prompt composer layout

- `WorkspacePromptInput` now uses a centered inner wrapper matching conversation max-width (`max-w-[760px]`).
- Composer remains in bottom section of `RunMainPanel`.
- Textarea uses 14px typography (`text-sm`).
- Chip/button row includes overflow fallback (`overflow-x-auto`) to avoid layout breaks on narrow widths.

### Prompt composer submit contract

Feature-owned `WorkspacePromptInput` submits a structured composer payload to the page controller:

```ts
type WorkspacePromptSubmitPayload = {
  text: string;
  files: string[];
  evidenceScopeId?: string | null;
  agentName?: string | null;
};
```

Follow-up messages for an existing run send this structured payload to `POST /api/v1/workspace/runs/{runId}/messages`. The follow-up body includes:

- `text` — trimmed composer text.
- `files` — runtime `filePath`/`uri` references selected in the composer. Internally, the composer keeps richer pending-file chip metadata for display/removal; `attachmentId` stays audit/display-only and is never submitted as a runtime file.
- `evidenceScopeId` — the selected evidence scope, when one is selected.
- `agentName` — the selected agent name, when one is selected.

First prompt promotion is different because no `runId` exists yet. The page promotes the local session by calling create-run and currently sends only:

- `sessionId`;
- `title`;
- `signal`.

The create-run request intentionally omits `initialMessage`, `files`, `evidenceScopeId`, and `agentName`. After create-run returns the persisted `runId`, the page sends the original prompt once through `POST /api/v1/workspace/runs/{runId}/messages/stream` with the normal structured message body. This prevents duplicate user-message persistence: create-run can bind the local shell to a backend run, while the streaming endpoint owns prompt persistence, token deltas, assistant message completion, and post-stream message-list invalidation.

#### Attach behavior

- The visible Attach control lives in the composer `+` tools menu as **Attach files**.
- **Attach files** is disabled before a `runId` or source `flowId` upload target exists, including local session shells that have not completed first prompt promotion.
- Attachment uploads use `multipart/form-data` with the upload part in multipart field `file`.
- Successful uploads are added to the dedicated attachment tray between the textarea and footer so the user can review or remove them before sending the follow-up message. The tray is capped to a compact scroll area that fits inside the fixed composer height; multiple chips or failed-upload messages scroll within the tray instead of clipping the textarea or footer. Removing a chip only removes that id from the pending composer payload; it does not delete the already-uploaded attachment record.

#### Evidence Scope behavior

- The Evidence Scope selector UI is intentionally hidden in the composer for this iteration. Do not expose a footer button or `+` menu item for selecting scope until product requirements change.
- The composer still owns controlled scope state with separate `selectedEvidenceScopeId` and `selectedEvidenceScopeLabel` values, and scope discovery still calls `GET /api/v1/workspace/evidence-scopes` with the source flow id (`flow_id`) and optional `tenant_id`.
- Prompt/attachment payloads use the id only after the current evidence-scope response includes that id as an enabled, UUID-backed option. If the selected id disappears from the response, is disabled, or the query errors, the composer clears the selected id and label state.
- Re-enable the selector only by changing the disabled composer tool flag (`SHOW_WORKSPACE_COMPOSER_SCOPE_TOOL`) and restoring the hidden menu item/trigger behavior.
- The selected `evidenceScopeId` is included in follow-up `/messages/stream` payloads after a `runId` exists when selection state is already valid.
- First prompt promotion still omits `evidenceScopeId` from create-run. After create-run returns the promoted `runId`, the subsequent `/messages/stream` call receives the selected `evidenceScopeId` when the selection is still validated by the evidence-scopes response.

#### Agent behavior

- The Agent selector UI is intentionally hidden in the composer for this iteration. Do not expose a footer button or `+` menu item for selecting an agent until product requirements change.
- Agent composer state is preserved: the default selected agent comes from the current run/detail state, and `availableAgents` can continue to be passed for future reactivation.
- The selected/default `agentName` is included in follow-up message payloads only.
- The selected `agentName` is not included in create-run payloads until backend schema support is added.
- Re-enable the selector only by changing the disabled composer tool flag (`SHOW_WORKSPACE_COMPOSER_AGENT_TOOL`) and restoring the hidden menu item/trigger behavior.

### Vertical layout stability (`RunMainPanel`)

- Prompt container and trace console heights are now explicitly `shrink-0` to preserve bottom visibility.
- `WorkspaceConversationThread` remains the scrollable area in the `min-h-0` flex column chain.

### Tests added

- Added `src/frontend/src/pages/AgentWorkspacePage/__tests__/conversation-components.test.tsx` covering:
  - WorkspaceConversationThread core message rendering, planning/context fallback cards, centered wrapper,
  - StepListCard status markers and long labels,
  - ToolChoiceCard compact/non-compact layout modes + selected summary/score rendering,
  - WorkspacePromptInput controls, typing, shortcut submit, callbacks, centered wrapper.

### Commands run and results

- `cd src/frontend && npm run test -- src/pages/AgentWorkspacePage/__tests__/conversation-components.test.tsx src/pages/AgentWorkspacePage/__tests__/workspace-layout.test.tsx src/pages/AgentWorkspacePage/__tests__/index.test.tsx` ✅ passed.
- `cd src/frontend && npm run lint` ⚠️ failed with repository-wide lint violations outside `AgentWorkspacePage` scope; representative current diagnostics include `NodeDescription/index.tsx:194 lint/a11y/noStaticElementInteractions`, Playwright utility `noConsole`, and GenericNode/ListSelection `noExplicitAny` findings.
- `cd src/frontend && npm run type-check` ⚠️ script runs `tsc` followed by `vite` and does not produce a finite non-interactive completion signal for this workflow.
- `cd src/frontend && npm run build` ✅ passed.

## Phase 5: Trace Console + Right Inspector Readability/Scroll Refinement

### Trace Console structure and tab behavior

- Trace console header typography was raised to readable 12px-equivalent (`text-xs`) and split into two horizontal regions: tabs on the left and run stats on the right.
- Tabs and stats now each have horizontal overflow fallback (`overflow-x-auto`) to preserve one-line readability instead of wrapping/compressing text.
- Collapse/expand control remains in place and unchanged in behavior.
- Trace tab fallback behavior remains unchanged when `run.trace.tabs` is empty: the bottom console still exposes Timeline, Raw events, Guardrails, and Retries / latency. The selected bottom-console tab is controlled by page-owned `traceConsoleTab`, with uncontrolled fallback behavior retained only for standalone `TraceConsoleBar` usage.

#### TraceConsoleBar child-page equivalent: stream-fed trace updates

- The local `TraceConsoleBar` documentation source of truth is this subsection plus the `Trace Console structure and tab behavior` and `Trace Console height and overflow strategy` sections. It should be treated as the TraceConsoleBar Confluence child-page equivalent until a separate published child page exists.
- `TraceConsoleBar` receives trace content plus its selected `traceConsoleTab` and `traceCollapsed` values from page-owned run/layout state and run-scoped trace queries. Stream events feed it indirectly through the reducer's `trace.event.created` handling and trace query invalidation/refetch; the bar does not subscribe to SSE, own stream parsing, or own the canonical page-level Trace Console tab/collapse state itself.
- Collapse, console-tab selection, and resize are UI concerns, not stream data concerns. Stream-fed trace updates must preserve the current `traceConsoleTab`, collapsed/expanded state, and persisted trace height so new trace rows can arrive without changing the user's console layout.
- The bottom console remains a collapsible debugging drawer for timeline/raw/guardrail/retry views. There is no center-panel Trace tab; bottom console tab clicks and stream updates should not move focus or change the `RunInspectorPanel` active tab.
- The bottom Guardrails console is data-backed. `TraceGuardrailsView` must render guardrail summary, checks, and events from run-scoped data instead of placeholder content.
- Bottom Guardrails console source priority is:
  1. `/guardrails` query data first when available.
  2. Run detail `guardrails`, `guardrailChecks`, and `guardrailEvents` only as fallback when `/guardrails` has no summary, check, or event data.
- `TraceGuardrailsView` must not render fake/static guardrail cards. If neither `/guardrails` nor run detail fallback fields provide displayable guardrail data, it must show `No guardrail checks or events recorded.` rather than synthetic cards.
- Guardrails console loading, error, and retry states are local to the bottom `TraceConsoleBar` Guardrails tab and must not alter or reuse inspector loading/error state.
- Guardrails status badges normalize both `warn` and `warning` to warning styling, `failed` to error styling, and `pass` to success styling so checks and events remain visually consistent across backend status spellings.

#### Step 7 final validation for TraceConsoleBar / run stream on 2026-06-07

This is the current Step 7 final validation record for the TraceConsoleBar and Agent Workspace run-stream area. Older Phase 5, Phase 6, 2026-06-05, and TopBar-specific command blocks in this document are historical context only; do not read them as the final Step 7 verification state. This pass updated only `docs/jai/agent-workspace-ui-layout.md`; backend validation was not required because no backend schemas, services, or routes changed.

- Focused Agent Workspace and workspace query Jest regression:

```bash
cd src/frontend && npm run test -- src/pages/AgentWorkspacePage/__tests__/trace-console-inspector.test.tsx src/pages/AgentWorkspacePage/__tests__/workspace-layout.test.tsx src/pages/AgentWorkspacePage/__tests__/index.test.tsx src/controllers/API/queries/workspace/__tests__/*.test.ts
```

Result: passed, exit status `0`. Jest ran `6` suites and `241` tests: `Test Suites: 6 passed, 6 total`; `Tests: 241 passed, 241 total`; `Snapshots: 0 total`; `Time: 38.152 s`. The shell expanded the workspace query glob to `use-post-create-run.test.ts`, `use-post-run-cancel.test.ts`, and `use-shared-workspace-hooks.test.ts`. npm emitted `Unknown env config "http-proxy"`; this warning did not affect the passing result. This confirms the changed scope's targeted tests passed.

- Frontend production build:

```bash
cd src/frontend && npm run build
```

Result: passed, exit status `0`. Vite transformed `6559` modules and completed with `✓ built in 1m 45s`. Existing build warnings remained limited to the mixed-unit Tailwind `screens` configuration, static/dynamic import chunking notes for `src/locales/en.json` and `src/controllers/API/index.ts`, and chunks larger than `500 kB` after minification. npm emitted `Unknown env config "http-proxy"`; this warning did not affect the build result.

- Repository-wide frontend lint:

```bash
cd src/frontend && npm run lint
```

Result: failed, exit status `1`. This is a repository-wide failure outside the changed docs-only scope; the changed scope's targeted tests passed in the focused Jest command above. Exact representative failing files/messages from the command output:

- `src/CustomNodes/GenericNode/components/NodeDescription/index.tsx:194:9 lint/a11y/noStaticElementInteractions` — `Static Elements should not be interactive.`
- `tests/utils/select-anthropic-model.ts:20:7 lint/suspicious/noConsole` — `Don't use console.`
- `tests/utils/select-gpt-model.ts:20:7 lint/suspicious/noConsole` — `Don't use console.`
- `tests/utils/upload-file.ts:50:12 lint/correctness/noUnusedVariables` — `This variable error is unused.`
- `src/CustomNodes/GenericNode/__tests__/restore-dismissed-node.test.tsx:18:35 lint/suspicious/noExplicitAny` — `Unexpected any. Specify a different type.`
- `src/CustomNodes/GenericNode/components/ListSelectionComponent/index.tsx:9:10 lint/correctness/noUnusedImports` — `Several of these imports are unused.`
- `src/CustomNodes/GenericNode/components/NodeOutputParameter/NodeOutputs.tsx:17:12 lint/suspicious/noExplicitAny` — `Unexpected any. Specify a different type.`
- Summary: Biome checked `2124` files, reported `Found 1084 errors` and `Found 179 warnings`, and stopped detailed reporting at `Diagnostics not shown: 1243`.

- Repository-wide frontend type check:

```bash
cd src/frontend && npm run type-check
```

Result: failed, exit status `2`. This is a repository-wide failure outside the changed docs-only scope; the changed scope's targeted tests passed in the focused Jest command above. Exact representative failing files/messages from the command output:

- `src/CustomNodes/GenericNode/__tests__/restore-dismissed-node.test.tsx:292:15 TS2739` — `Type '{ value: string; }' is missing the following properties from type 'InputFieldType': type, required, list, show, readonly`.
- `src/CustomNodes/GenericNode/components/NodeDialogComponent/index.tsx:256:16 TS2739` — `ParameterRenderComponent` props are missing `showParameter` and `inspectionPanel`.
- `src/CustomNodes/GenericNode/components/NodeDialogComponent/index.tsx:268:20 TS2352` — conversion of `InputFieldType` to `{ disabled: boolean }` may be a mistake.
- `src/CustomNodes/GenericNode/components/NodeInputField/index.tsx:190:12 TS2741` — `inspectionPanel` is missing for `CustomParameterComponent`.
- `src/CustomNodes/GenericNode/components/outputModal/index.tsx:35:27 TS2339` — `Property 'message' does not exist on type 'OutputLogType | LogsLogType[]'.`
- `src/CustomNodes/helpers/__tests__/check-code-validity.test.ts:4:31 TS2352` — conversion of an incomplete custom component fixture to `NodeDataType` may be a mistake because `id` is missing.
- `src/components/core/canvasControlsComponent/__tests__/Dropdowns.test.tsx:97:23 TS2322` — `Property 'isOpen' does not exist on type 'IntrinsicAttributes'.`
- `src/components/core/dropdownComponent/__tests__/dropdownValueReset.test.tsx:140:8 TS2739` — `Dropdown` props are missing `editNode`, `handleOnNewValue`, and `disabled`.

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
  - Data source priority is `GET /api/v1/workspace/runs/{run_id}/events`, then `/trace.rawEvents`, then selected run detail `traceEvents`, then chrome run model `traceEvents`; all sources are display-safe sanitized event envelopes, not raw hidden prompts or tool payload dumps.
  - The events endpoint response is accepted with either `events[]` or `items[]`; UI code must normalize both before rendering the Raw events tab.
- **Guardrails**:
  - Summary cards render Status, Passed, Total, and Warnings/Failures from `run.guardrails`, `run.guardrailChecks`, and `run.guardrailEvents`.
  - The compact card grid is responsive (`2 / 4` columns at narrow/wide widths) and sits above stacked/two-column Checks and Events sections.
  - Rendering is data-backed with `/guardrails` query data taking precedence over run detail fallback fields; fallback fields are used only when `/guardrails` has no summary, check, or event data.
  - Fake/static guardrail cards are prohibited; absent data must render empty/loading/error states instead of synthetic guardrail content.
- **Retries / latency**:
  - Refined bar row spacing and timestamp/value alignment.
  - Preserved metric cards (`p50/p95/max/retries`).
  - Latency source priority is data-backed from `GET /api/v1/workspace/runs/{run_id}/ops` `latencySamples` (`/ops.latencySamples`). Retry groups come from `GET /api/v1/workspace/runs/{run_id}/trace` `retryGroups` (`/trace.retryGroups`), with selected run detail used only as a safe fallback.
  - Retry groups live on the frontend trace domain as `TraceState.retryGroups?: TraceRetryGroup[]`; the bottom console maps backend groups into display-safe `{ id, label, reason, count, eventCount }` rows without moving retry-group rendering into the center conversation panel.
  - Metrics merge ops summary/items, normalized events, retry groups, and run detail fallback so `p50`, `p95`, `max`, and `retries` remain populated from the best available compatible source.
  - Latency samples and retry groups have explicit combined empty states: no latency, no retry groups, and no latency-or-retry-groups are distinct user-visible states.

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
  - `TraceGuardrailsView` data-backed summary rendering.
  - `TraceGuardrailsView` data-backed checks rendering.
  - `TraceGuardrailsView` data-backed events rendering.
  - `TraceGuardrailsView` empty, loading, and error states.
  - `TraceRetriesView` metrics and empty-state handling.
  - `RunInspectorPanel` overview rendering, tab switching callback, and compact `ToolChoiceCard` rendering.

### Commands run and results

- `cd src/frontend && npm run test -- src/pages/AgentWorkspacePage/__tests__/trace-console-inspector.test.tsx src/pages/AgentWorkspacePage/__tests__/conversation-components.test.tsx src/pages/AgentWorkspacePage/__tests__/workspace-layout.test.tsx src/pages/AgentWorkspacePage/__tests__/index.test.tsx` ✅ passed.
- `cd src/frontend && npm run lint` ⚠️ failed with repository-wide Biome diagnostics outside `AgentWorkspacePage` scope; representative current diagnostics include `NodeDescription/index.tsx:194 lint/a11y/noStaticElementInteractions`, Playwright utility `noConsole`, and GenericNode/ListSelection `noExplicitAny` findings.
- `cd src/frontend && npm run type-check` ⚠️ failed with repository-wide TypeScript diagnostics outside `AgentWorkspacePage` scope; representative current diagnostics include GenericNode `TS2739` fixture/prop errors, `NodeInputField` missing `inspectionPanel`, and dropdown test prop-shape errors. See the Step 7 final validation section for the exact latest command result.
- `cd src/frontend && npm run build` ✅ passed.

## Phase 6: Final Regression Pass

### Final component hierarchy

- `AgentWorkspacePage`
  - `RunSidebar` (left, full height)
  - right column (`WorkspaceTopBar` + content row)
    - `RunMainPanel` (`RunHeader` + feature-owned `WorkspaceConversationThread` + feature-owned `WorkspacePromptInput` + `TraceConsoleBar`)
    - `RunInspectorPanel` (`InspectorTabs` + synchronized tab content)

### Final layout rules

- Sidebar remains fixed-width (`w-[288px]`) and full-height (`h-full`) in page row.
- Main workspace column is `flex-1 min-w-0 flex-col`; top bar is scoped to this column.
- Main content row remains `flex min-h-0 flex-1` to preserve internal scroll areas.
- Filter controls remain no-wrap (`flex-nowrap`) with horizontal overflow fallback.
- Conversation and composer remain centered via shared max-width wrapper.

### Header / unwanted-bar fix status

- No extra header or tab bar is rendered between `RunHeader` and the conversation thread.
- Header compactness and direct conversation continuity remain preserved.

### Trace Console and Inspector scroll strategy

- Trace console keeps collapsed/expanded fixed heights with internal overflow.
- Trace views (`Timeline`, `Raw events`, `Guardrails`, `Retries`) keep internal scroll behavior.
- Inspector remains fixed-width with internal vertical scrolling.

### Accessibility regression checks

- Filter controls expose selected state with `role="tab"` + `aria-selected` (and keep `aria-pressed`).
- Main and inspector tabs expose selected state with `role="tab"` + `aria-selected`.
- Prompt composer submit shortcut supports both Ctrl+Enter and Cmd+Enter.
- `AgentWorkspacePage` owns the global Cmd/Ctrl+K keydown listener that focuses the `RunSidebar` search input. `RunSidebar` stays presentational/controlled for this shortcut: it renders the search input, renders the platform-aware hint (`⌘K` on macOS-like platforms, `Ctrl K` otherwise), and forwards `searchInputRef`; it must not register a global `window` keydown listener.

### Final test plan and commands run

This section reflects the final validation commands actually run on 2026-06-07 for the current docs-only update. Backend validation not required because no backend schemas/services/routes changed.

- `cd src/frontend && npm run test -- src/pages/AgentWorkspacePage/__tests__/trace-console-inspector.test.tsx src/pages/AgentWorkspacePage/__tests__/workspace-layout.test.tsx src/pages/AgentWorkspacePage/__tests__/index.test.tsx src/controllers/API/queries/workspace/__tests__/*.test.ts` — passed, exit status `0`; `6` suites and `241` tests passed.
- `cd src/frontend && npm run build` — passed, exit status `0`; Vite transformed `6559` modules and completed with `✓ built in 1m 45s`, with existing Tailwind/import/chunk-size warnings only.
- `cd src/frontend && npm run lint` — failed, exit status `1`; representative repository-wide Biome diagnostics included `src/CustomNodes/GenericNode/components/NodeDescription/index.tsx:194:9 lint/a11y/noStaticElementInteractions`, `tests/utils/select-anthropic-model.ts:20:7 lint/suspicious/noConsole`, `tests/utils/upload-file.ts:50:12 lint/correctness/noUnusedVariables`, and GenericNode/ListSelection `noExplicitAny` diagnostics. Biome checked `2124` files and reported `1084` errors plus `179` warnings. The changed scope's targeted tests passed.
- `cd src/frontend && npm run type-check` — failed, exit status `2`; representative repository-wide TypeScript diagnostics included `src/CustomNodes/GenericNode/__tests__/restore-dismissed-node.test.tsx:292:15 TS2739`, `src/CustomNodes/GenericNode/components/NodeDialogComponent/index.tsx:256:16 TS2739`, `src/CustomNodes/GenericNode/components/NodeInputField/index.tsx:190:12 TS2741`, `src/CustomNodes/GenericNode/components/outputModal/index.tsx:35:27 TS2339`, and `src/components/core/dropdownComponent/__tests__/dropdownValueReset.test.tsx:140:8 TS2739`. The changed scope's targeted tests passed.

### Known limitations

- UI still uses `MOCK_AGENT_WORKSPACE_RUN` only as fallback/demo data in compatibility paths; selected persisted runs load messages and conversation stream state from `/api/v1/workspace/runs/{runId}/messages` and `/api/v1/workspace/runs/{runId}/messages/stream`.
- Backend run messages, attachments, and SSE stream routes are implemented under `/api/v1/workspace`.
- Conversation streaming executes through the existing playground/build pipeline and adapter boundary. Token deltas are transient client-only partial messages until a complete persisted assistant `WorkspaceRunMessageRead` arrives and the message list refetch confirms the transcript.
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
  sessionId?: string | null; // optional selected Agent Workspace session id; max 255 safe characters
  tenantId?: string | null; // accepted for shape compatibility but not trusted for persistence
  environment?: string | null; // max 255 chars
  scope?: string | null; // accepted for shape compatibility but not trusted for persistence
};
```

Unknown body fields are rejected by the write schema. The server derives tenant and scope from trusted server-side identity: tenant is read from current-user tenant/workspace/organization attributes when available, and client-supplied `tenantId` is not trusted; scope is persisted as `user` unless the client already supplied `user`. `sessionId` is trusted only as a routing key after validation: the backend strips whitespace, rejects empty values, limits length to 255 characters, and accepts only letters, numbers, underscores, hyphens, periods, and colons.

**Initial-message behavior**

When `initialMessage` is present, the backend persists it as the first user message for the selected workspace run session, with session metadata linking the message to the workspace run and current user. If `sessionId` is omitted, the selected session is the backwards-compatible generated `workspace-run-{run_id}` id. The create response does not echo the initial message and does not expose hidden prompts or any raw prompt/tool payload data.

**Create events**

Successful create-run requests write sanitized `session.promoted` and `run.created` workspace events. If `initialMessage` is present and persisted, creation also writes a sanitized `message.created` event for that first user message.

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

New runs start as `PENDING` and return only the sanitized summary fields above. They receive the provided sanitized `sessionId` during first-message promotion, or a generated `workspace-run-{run_id}` session id when older clients omit `sessionId`.

#### `POST /api/v1/workspace/runs/{run_id}/branch`

**RunMainPanel branch action child-page equivalent:** `RunMainPanel` exposes `onBranchRun` and receives loading/disabled state from `AgentWorkspacePage`; it never calls workspace APIs directly. `RunHeader` renders the button only when `RunMainPanel` has a persisted run, so local shells without a `runId` do not expose Branch.

Creates a child workspace run from a persisted owner/private source run owned by the current active user. Shared/public virtual runs are not branchable through this owner/private route yet.

**Request**

- Authentication: required; caller must resolve through the current active user dependency.
- Path parameters:
  - `run_id: UUID` — persisted source workspace run identifier.
- Body:

```ts
type WorkspaceRunBranchCreate = {
  title?: string; // default "Untitled run", 1..255 chars
  fromMessageId?: string | null; // UUID branch boundary message
  copyEvidenceScope?: boolean; // default false
  copyMemoryScope?: boolean; // default false
  copyToolChoices?: boolean; // default false
  initialMessage?: string | null; // max 10,000 chars
};
```

The frontend Branch action currently sends a generated title (`Branch of {source session title}`) and enables evidence, memory, and tool-choice copying. The backend also accepts snake_case aliases from `WorkspaceRunBranchCreate` (`from_message_id`, `copy_evidence_scope`, `copy_memory_scope`, `copy_tool_choices`, and `initial_message`).

**Success behavior**

- The response returns the child `WorkspaceRunSummary` with `parentRunId` pointing at the source run and a `PENDING` child status.
- The frontend creates or upserts a sidebar session for the child run immediately, adds the child run summary to the local run-detail map, selects the child session, and sets the selected `runId` to the child run id. Subsequent run-detail refetches for that same id are still merged when their UI-visible signature changes.
- After inserting and selecting the child, the branch mutation invalidates source and child run-detail/message queries plus shared sessions. `AgentWorkspacePage` also refreshes shared sessions and keeps the child summary in the local run map so the selected child renders immediately while React Query repopulates detail/message cache.
- The source run is not mutated by the UI; the backend is responsible for source/child audit events and optional evidence, memory, and tool-choice copy behavior.

**Responses**

- `200 OK`: returns `WorkspaceRunSummary` for the child run.
- `404 Not Found`: returned when the source run does not exist, is a shared/public virtual run, or is not authorized for the current user.
- `422 Unprocessable Entity`: returned by FastAPI/Pydantic path/body validation.

#### `POST /api/v1/workspace/runs/{run_id}/cancel`

Soft-cancels one persisted active workspace run owned by the current active user. This endpoint is a persisted run-state transition for the `WorkspaceTopBar` Stop control and the chat composer Stop control: it marks the run as failed, records safe cancellation metadata, and appends a `run.failed` workspace event with `payload.cancelled === true`. It does **not** guarantee that an already-running execution worker or background task has been killed.

**Request**

- Authentication: required; caller must resolve through the current active user dependency.
- Path parameters:
  - `run_id: UUID` — persisted workspace run identifier. The run must belong to a flow owned by the current user and must have been created by the current user.
- Body:

```ts
type WorkspaceRunCancelRequest = {
  reason?: string | null; // optional, max 10,000 chars; blank strings are ignored
};
```

**Success behavior**

- Active `PENDING`, `RUNNING`, and `BLOCKED` runs are stored as `FAILED` because the workspace contract does not currently expose a `CANCELLED` status enum.
- `failedAt` and `updatedAt` are set to the cancel timestamp.
- Run metadata receives only the safe cancellation keys `cancelled`, `cancelled_at`, `cancel_reason` when provided, and `cancelled_by`.
- A `run.failed` event is appended with `run_id`, `status: "FAILED"`, `cancelled: true`, and the safe cancellation metadata. Existing stream reducers handle this event as a terminal failed status update.

**Response**

```ts
type WorkspaceRunCancelResponse = {
  cancelled: true;
  eventId: string; // UUID of the appended workspace event
  status: "FAILED";
  metadata: {
    cancelled: true;
    cancelled_at: string; // ISO datetime
    cancel_reason?: string;
    cancelled_by: string; // UUID
  };
  run?: WorkspaceRunSummary | null;
};
```

The response metadata is intentionally narrower than raw run metadata and must not expose secrets, prompts, hidden reasoning, credentials, raw tool payloads, or unrelated stored metadata keys.

**Responses**

- `200 OK`: returns `WorkspaceRunCancelResponse`.
- `404 Not Found`: returned when the run does not exist, belongs to a foreign flow, or belongs to an owned flow but was created by another user. These cases intentionally share the missing-run response to avoid cross-user existence leaks.
- `409 Conflict`: returned when the run is already terminal (`COMPLETED` or `FAILED`).
- `422 Unprocessable Entity`: returned by FastAPI/Pydantic path/body validation.

#### `GET /api/v1/workspace/runs/{run_id}/export`

**RunMainPanel export action child-page equivalent:** `RunMainPanel` exposes `onExportRun` and passes export loading state down to `RunHeader`; export orchestration and browser download creation stay in `AgentWorkspacePage`, not in presentational header code.

Exports one persisted workspace run owned by the current active user. Export is a download-only action in the workspace UI and does not create, select, rename, pin, lock, or otherwise mutate workspace client state.

**Request**

- Authentication: required; caller must resolve through the current active user dependency.
- Path parameters:
  - `run_id: UUID` — workspace run identifier.
- Query parameters:

| Name               | Type                 | Default | Notes                                                                          |
| ------------------ | -------------------- | ------- | ------------------------------------------------------------------------------ |
| `format`           | `json` or `markdown` | `json`  | Selects a structured JSON export or Markdown download.                         |
| `include_trace`    | boolean              | `false` | Includes sanitized trace data only when server-side export policy permits it.  |
| `include_evidence` | boolean              | `true`  | Includes sanitized evidence only when server-side export policy permits it.    |
| `include_memory`   | boolean              | `false` | Includes sanitized memory only when requested and policy permits it.           |
| `include_ops`      | boolean              | `true`  | Includes sanitized ops metrics only when server-side export policy permits it. |

**Download behavior**

- JSON export responses are downloaded as `application/json` using the server response body.
- Markdown export responses are downloaded as `text/markdown`; the backend may return a `Content-Disposition` filename such as `workspace-run-{run_id}.md`.
- If no server filename is provided, the frontend derives a stable filename from the run id and requested format.
- Successful downloads do not invalidate, refetch, insert, select, or mutate workspace sessions, run detail, messages, tabs, shared-session state, or local shell state. Failures only show the workspace error banner.

**Responses**

- `200 OK`: returns a `WorkspaceRunExport` JSON object for `format=json` or a Markdown `Response` for `format=markdown`.
- `404 Not Found`: returned when the run does not exist or is not authorized for the current user.
- `422 Unprocessable Entity`: returned by FastAPI/Pydantic validation, including unsupported formats.

#### `POST /api/v1/workspace/runs/{run_id}/memory/{memory_entry_id}/rollback`

Rolls back one rollbackable memory entry for a persisted workspace run owned by the current active user. This endpoint is an Inspector Memory-tab action, not a center-conversation action.

**Request**

- Authentication: required; caller must resolve through the current active user dependency.
- Path parameters:
  - `run_id: UUID` — workspace run identifier.
  - `memory_entry_id: UUID` — memory ledger entry to roll back.
- Body:

```ts
type WorkspaceRunMemoryRollbackRequest = {
  reason: string; // required non-empty inspector rollback reason, 1..10,000 chars after trimming
};
```

The frontend must send a non-empty rollback reason from the Memory inspector action. It may use the fixed accessible inspector reason until a richer prompt/modal exists. Empty, whitespace-only, omitted, or non-string reasons are invalid client states and should be rejected before calling the API.

**Success behavior**

- The backend appends a sanitized rollback memory/event record and returns the updated memory rollback result.
- The frontend performs targeted refreshes for the selected run's memory, run detail, and run events/audit data so the Memory ledger, run aggregate, and event trail are server-authoritative.
- Rollback pending state is row-aware: the clicked memory entry is tracked while the mutation is in flight, all rollback buttons are disabled to prevent duplicate/concurrent rollback submissions, and only the targeted row shows `Rolling back…`.
- Success must not change the active inspector tab, inspector width, or center conversation layout. The Memory inspector remains selected if it was selected before rollback, and the conversation column stays conversation-only while data refreshes.

**Responses**

- `200 OK`: returns the sanitized rollback result for the memory entry.
- `404 Not Found`: returned when the run or memory entry does not exist or is not authorized for the current user.
- `409 Conflict`: returned when the memory entry is not rollbackable or was already rolled back.
- `422 Unprocessable Entity`: returned by FastAPI/Pydantic path/body validation, including blank or missing `reason`.

#### `POST /api/v1/workspace/approvals/{approval_id}/resolve`

Resolves one Agent Workspace approval request through the active unified approval action endpoint. Older endpoint-family references such as `/approve`, `/deny`, or `/review` for Agent Workspace approvals are stale documentation and must be treated as obsolete; clients should call the unified `/resolve` route instead.

**Request**

- Authentication: required; caller must resolve through the current active user dependency.
- Path parameters:
  - `approval_id: UUID` — approval request identifier.
- Body:

```ts
type WorkspaceApprovalRequestResolve = {
  action: "review" | "approve" | "deny";
  comment?: string | null; // max 10,000 chars
};
```

The current backend write schema accepts only `action` and optional `comment`. It does not accept a generic `payload` field unless the backend schema is expanded. Frontend callers must not forward arbitrary action payload data to this endpoint under the current contract.

**Success behavior and required refreshes**

- The backend returns the updated approval request and may update the owning run status, including unblocking or terminal status changes depending on the action.
- After an approval resolve action settles with a returned `runId`, the frontend must refresh the selected run detail, TopBar summary, and run events so approval cards, chrome status/attention counts, and the audit/event trail reflect the server-authoritative resolution.
- The frontend must also refresh sidebar/shared sessions when the resolution changes run status so the run list reflects unblocked, approved, denied, completed, or failed state without waiting for a later poll.
- If a new frontend hook or handler is added for this endpoint, include an inline comment near the mutation or success/settled handler explaining that these refreshes are required because approval resolution can change run detail, TopBar attention/status, run events, and sidebar/shared-session status.

**Responses**

- `200 OK`: returns the updated `WorkspaceApprovalRequestRead`.
- `404 Not Found`: returned when the approval or owning run does not exist or is not authorized for the current user. Foreign-resource cases intentionally use the same missing-resource response.
- `422 Unprocessable Entity`: returned by FastAPI/Pydantic path/body validation, including invalid UUID path values, invalid `action` values, overlong `comment`, or unknown body fields such as a generic `payload`.

#### `GET /api/v1/workspace/runs/{run_id}/memory/export`

Exports sanitized memory ledger data for one persisted workspace run owned by the current active user. This endpoint is scoped to the Memory inspector export action and must not be confused with the full-run export route.

**Request**

- Authentication: required; caller must resolve through the current active user dependency.
- Path parameters:
  - `run_id: UUID` — workspace run identifier.
- Query parameters:

| Name     | Type   | Default | Notes                                             |
| -------- | ------ | ------- | ------------------------------------------------- |
| `format` | `json` | `json`  | Only sanitized JSON memory export is in contract. |

**Download behavior**

- The frontend downloads the response as `workspace-run-{runId}-memory.json`, where `{runId}` is the selected run id in frontend camel-case notation.
- The response body is sanitized JSON. Redacted memory values remain redacted, and the frontend must not attempt to restore, infer, hydrate, or re-request redacted values from the export payload.
- Successful downloads do not invalidate, refetch, insert, select, or mutate workspace sessions, run detail, memory query data, messages, tabs, shared-session state, inspector width, or local shell state. Failures render the Memory inspector section-level action error while keeping the current ledger visible.

**Responses**

- `200 OK`: returns sanitized JSON memory export data.
- `404 Not Found`: returned when the run does not exist or is not authorized for the current user.
- `422 Unprocessable Entity`: returned by FastAPI/Pydantic path/query validation, including unsupported formats.

#### `PATCH /api/v1/workspace/runs/{run_id}`

Updates safe display-level fields for one accessible workspace run, including owner/private runs and current-user persisted shared/public runs. Shared/public access is verified from persisted run metadata plus the server-derived virtual flow id, not from client-provided virtual/source/user/tenant ids.

**Request**

- Authentication: required; caller must resolve through the current active user dependency.
- Path parameters:
  - `run_id: UUID` — workspace run identifier. The run must either belong to a flow owned by the current user and have been created by the current user, or be a current-user persisted shared/public run whose source provenance can be verified from persisted run metadata and a server-derived virtual flow id.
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

Forbidden immutable fields include run identity, ownership, tenancy, execution state, source/virtual provenance, user authority, and timestamps: `id`, `flowId`, `sessionId`, `traceId`, `status`, `tenantId`, `environment`, `scope`, `createdBy`, `parentRunId`, `sourceFlowId`, `source_flow_id`, `virtualFlowId`, `virtual_flow_id`, `userId`, `user_id`, `createdAt`, `updatedAt`, `startedAt`, `completedAt`, and `failedAt`. Unknown top-level fields are rejected by the write schema. The UI must treat client-held source, virtual, user, and tenant ids as display/query context only, never as patch authority.

**Responses**

- `200 OK`: returns the updated `WorkspaceRunSummary`.
- `404 Not Found`: returned when the run does not exist, belongs to a foreign flow, belongs to an owned flow but was created by another user, has malformed shared/public provenance, is a shared/public run for another user, or points at a source flow that is no longer public. These foreign-resource cases intentionally use the same missing-run response so the API does not leak cross-user run existence. Shared session rename/delete remains separate from this run display-metadata patch route.
- `422 Unprocessable Entity`: returned by FastAPI/Pydantic path/body validation, including attempts to send forbidden immutable fields as unknown top-level body fields.

The patch response preserves the sensitive-data boundary: it does not expose raw secrets, prompts, hidden reasoning, credentials, raw tool payloads, or arbitrary raw metadata payloads.

**RunHeader child-page equivalent: actions and More-menu behavior**

- `RunHeader` is presentational: it receives `onBranchRun`, `onExportRun`, `onOpenRunMenu`, `isBranchingRun`, `isExportingRun`, `isUpdatingRun`, and `actionsDisabled` from `RunMainPanel`/`AgentWorkspacePage`, and it does not import or call API hooks.
- Branch, Export, and More buttons have explicit accessible labels and are disabled while another run action is pending so duplicate branch/export/update requests cannot be started from the header. The stopping/cancellation behavior is intentionally excluded from this header and is owned by `WorkspaceTopBar` plus the chat composer stop control.
- The More menu is available only for the selected persisted run. Opening it seeds draft state from the selected run title, `display.pinned`, and `display.scopeLocked`.
- Saving the menu renames the run title through `PATCH /api/v1/workspace/runs/{run_id}` with `title`, `pinned`, and `scopeLocked`. Pin/unpin and scope lock/unlock controls call the same patch route immediately with the toggled flag plus the current title and companion flag. Scope Lock is disabled for local shells or any selected item without a `runId` because there is no persisted run metadata to patch.
- The UI applies an optimistic update to the selected run detail and both in-memory sidebar session lists before awaiting the backend response. The optimistic update changes the visible title and selected run display flags (`pinned`, `scopeLocked`) without altering immutable run identity, status, tenant, scope, timestamps, or session ids. While the PATCH request is pending, Scope Lock remains disabled so a second scope-lock mutation cannot overlap the in-flight update.
- On success, the UI merges the returned `WorkspaceRunSummary`, refreshes draft fields from the response, refetches the selected run detail, and refetches shared sessions so server ordering/display state wins.
- On failure, the UI rolls back the run-detail map, workspace session list, persisted session list, selected session id, and selected run id to the pre-mutation snapshot, restores the toggled draft control when applicable, and shows a user-visible action-specific error (for example, an unable-to-update-scope-lock message for Scope Lock instead of a silent failure).

#### `GET /api/v1/workspace/runs/{run_id}`

Returns the frontend-ready Agent Workspace run detail payload for one accessible owner/private or current-user persisted shared/public run. The route is authenticated and must resolve the caller through the current active user dependency before exposing run state.

**Request**

- Authentication: required; caller must be the current active user.
- Path parameters:
  - `run_id: UUID` — workspace run identifier. The run must either belong to a flow owned by the current user and have been created by the current user, or be a current-user persisted shared/public run whose source provenance can be verified from persisted run metadata and a server-derived virtual flow id.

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

The frontend-required camelCase fields include `runDisplayId`, `agentName`, `agentPath`, `startedAt`, `initiatedBy`, `currentStep`, `totalSteps`, `toolChoices`, `guardrailChecks`, `guardrailEvents`, `evidenceSources`, `traceEvents`, `memoryLedger`, `opsEvalMetrics`, and `latencySamples`. Trace retry groups are normalized into the frontend trace domain at `TraceState.retryGroups?: TraceRetryGroup[]`.

Repository-level events compatibility strategy: Raw events consumers should prefer `GET /api/v1/workspace/runs/{run_id}/events`, normalize endpoint responses that expose either `events[]` or `items[]`, and only then fall back to `/trace.rawEvents`, selected run detail `traceEvents`, and the chrome run model `traceEvents`. The frontend hook's `eventType` filter is serialized to the backend query parameter `type`; the frontend does not send a separate `eventType` query parameter unless the backend contract changes.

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
  notificationAttentionCount: number;
  runHeaderChipValues: {
    runId: string;
    path: string;
  };
};
```

The display contract explicitly treats notifications as attention counts, not unread counts unless a future read-state API is introduced. It includes `environmentChipText`, `scopeChipText`, `scopeLocked`, `tenantChipText`, `topBarTitle`, `statusText`, `metricsText.step`, `metricsText.elapsed`, `metricsText.events`, `metricsText.p95`, `metricsText.tokens`, `metricsText.cost`, `approvalsText`, `notificationAttentionCount`, `runHeaderChipValues.runId`, and `runHeaderChipValues.path`.

**Trace and sensitive-data boundary**

The run detail endpoint returns trace summaries and references only. It does not expose raw trace payloads, hidden prompts, secrets, credentials, hidden reasoning, or raw tool payloads in the `trace`, `traceEvents`, `events`, or related summary fields. Child read schemas intentionally omit raw JSON payload fields such as stage/tool/metric/check/source `metadataJson`, event `payloadJson`, and memory-entry `value`; run-level `metadataJson` is returned as an empty object while allowlisted display arrays are sanitized before serialization.

#### `GET /api/v1/workspace/runs/{run_id}/messages`

Returns cursor-paginated conversation messages for one workspace run that belongs to and was created by the current active user.

**Request**

- Authentication: required; caller must resolve through the current active user dependency.
- Ownership: `run_id` must identify a run whose flow belongs to the caller and whose `createdBy` matches the caller. Missing runs, runs attached to foreign flows, and runs created by another user all return the same `404 Not Found` response so the API does not reveal foreign resource existence.
- Path parameters:
  - `run_id: UUID` — workspace run identifier.
- Query parameters:
  - `order_by: "timestamp" | null` — optional ordering field. `timestamp` is the only supported value; omitted/null defaults to timestamp ordering. Frontend clients must send the snake_case query key.
  - `limit: number` — optional page size, default `50`, minimum `1`, maximum `100` at the route layer. The service also caps direct callers at `100`.
  - `cursor: string | null` — optional opaque message cursor from the previous page. Cursors encode the last returned message timestamp and ID and must be treated as opaque by clients.

**Responses**

- `200 OK`: returns `WorkspaceRunMessageListResponse`. Runs without a workspace `sessionId` return an empty page.
- `400 Bad Request`: returned when `cursor` cannot be decoded as a valid message cursor. The service detail is `"Invalid cursor"`.
- `404 Not Found`: returned when the run does not exist or is not authorized for the current user. Foreign-resource cases intentionally use the same missing-run response.
- `422 Unprocessable Entity`: returned by FastAPI/Pydantic query/path validation for invalid UUID path values or route-level `limit` bounds, and by the service when `order_by` is any value other than `timestamp`.

**`WorkspaceRunMessageListResponse` response schema**

The API serializes fields with frontend camelCase aliases:

```ts
type WorkspaceRunMessageListResponse = {
  items: WorkspaceRunMessageRead[];
  nextCursor: string | null; // schema field: next_cursor
};

type WorkspaceRunMessageRead = {
  id: string; // UUID
  flowId: string | null; // UUID, schema field: flow_id
  sessionId: string;
  timestamp: string; // ISO datetime
  actor: "user" | "assistant" | "tool" | string | null;
  sender: string;
  senderName: string;
  text: string;
  files: string[];
  error: boolean;
  edit: boolean;
  category: string;
  contentBlocks: Record<string, unknown>[];
  sessionMetadata: Record<string, unknown> | null;
};
```

**Validation and security notes**

- Message records are selected only by the verified run's `flowId` and `sessionId`; messages from other flows or sessions are not included even if a cursor is reused.
- Message actor is normalized for frontend rendering from persisted sender fields (`user`/`human` → `user`, `tool`/`function` → `tool`, otherwise `assistant`).
- `contentBlocks` and `sessionMetadata` are sanitized before serialization so sensitive public-metadata keys are not exposed through the message list.

#### `POST /api/v1/workspace/runs/{run_id}/messages`

Persists a user-authored continuation message for one workspace run and records a sanitized `message.created` workspace event.

**Request**

- Authentication: required; caller must resolve through the current active user dependency.
- Ownership: `run_id` must identify a run whose flow belongs to the caller and whose `createdBy` matches the caller. Missing runs, runs attached to foreign flows, and runs created by another user all return `404 Not Found`.
- Path parameters:
  - `run_id: UUID` — workspace run identifier.
- Body:

```ts
type WorkspaceRunMessageCreate = {
  text: string; // required, 1..10,000 chars after string trimming
  files?: string[]; // default [], max 20 entries
  evidenceScopeId?: string | null; // UUID, schema field: evidence_scope_id
  agentName?: string | null; // accepted for shape compatibility, max 255 chars
};
```

Unknown body fields are rejected by the write schema. If the run does not yet have a `sessionId`, the backend creates one before persisting the message. Because the current backend schema stores `evidenceScopeId`/`evidence_scope_id` as a UUID, the frontend composer omits default display scopes such as `finance_curated` and any non-UUID `scope` value instead of sending them.

**Run status and execution behavior**

- `PENDING` and `BLOCKED` runs move to `RUNNING` when the message is accepted.
- `COMPLETED` and `FAILED` runs reject messages with `409 Conflict` unless a continuation adapter explicitly permits terminal-run continuation. The default adapter does not continue terminal runs.
- The response's `executionMetadata.executionContinued` is currently `false`; accepting the message persists state and emits the event but does not claim that execution resumed.

**Responses**

- `200 OK`: returns `WorkspaceRunMessageCreateResponse`.
- `404 Not Found`: returned when the run does not exist or is not authorized for the current user. Foreign-resource cases intentionally use the same missing-run response.
- `409 Conflict`: returned when a terminal run cannot accept a continuation message.
- `422 Unprocessable Entity`: returned by FastAPI/Pydantic path/body validation for invalid UUIDs, missing/blank/too-long `text`, more than 20 files, invalid `evidenceScopeId`, too-long `agentName`, or unknown body fields.

**`WorkspaceRunMessageCreateResponse` response schema**

The response extends `WorkspaceRunMessageRead` with execution metadata:

```ts
type WorkspaceRunMessageCreateResponse = WorkspaceRunMessageRead & {
  executionMetadata: {
    run_id: string; // UUID
    run_status: "PENDING" | "RUNNING" | "BLOCKED" | "COMPLETED" | "FAILED";
    previous_run_status:
      | "PENDING"
      | "RUNNING"
      | "BLOCKED"
      | "COMPLETED"
      | "FAILED";
    event_id: string; // UUID of the persisted workspace event
    event_sequence: number;
    continuation_requested: boolean;
    execution_continued: boolean;
  };
};
```

`executionMetadata` currently uses the service's persisted snake_case keys inside the metadata object.

**Validation and security notes**

- The persisted workspace event payload is intentionally summary-only: `message_id`, `flow_id`, `session_id`, `workspace_run_id`, `files_count`, `evidence_scope_id`, and `text_length`.
- The `message.created` event does not include raw message text, file contents, hidden prompts, credentials, hidden reasoning, or raw tool payloads.
- Response message metadata is sanitized the same way as message-list payloads.

#### `POST /api/v1/workspace/runs/{run_id}/attachments`

Uploads a file and attaches the stored artifact to one workspace run owned by the current active user. The `/attachments` route is the Agent Workspace attachment contract.

**Request**

- Authentication: required; caller must resolve through the current active user dependency.
- Ownership: `run_id` must identify a run whose flow belongs to the caller and whose `createdBy` matches the caller. Missing runs, runs attached to foreign flows, and runs created by another user all return `404 Not Found`.
- Content type: `multipart/form-data`.
- Path parameters:
  - `run_id: UUID` — workspace run identifier.
- Form fields:
  - `file: UploadFile` — required file part. The form alias must be `file`.
  - `purpose: string | null` — optional form field, maximum `255` chars.
  - `evidenceScopeId: UUID | null` — optional form field, schema field `evidence_scope_id`. The frontend only appends `evidence_scope_id` when the selected scope value is a UUID; default or display-only scopes are omitted.

**Responses**

- `200 OK`: returns `WorkspaceRunAttachmentRead`.
- `404 Not Found`: returned when the run does not exist or is not authorized for the current user. Foreign-resource cases intentionally use the same missing-run response.
- `413 Payload Too Large`: returned when `UploadFile.size` or the bytes actually read exceed `settings.max_file_size_upload` in MB.
- `422 Unprocessable Entity`: returned by FastAPI/Pydantic multipart/path/form validation for missing `file`, invalid UUID path/form values, too-long `purpose`, or malformed multipart input.

**`WorkspaceRunAttachmentRead` response schema**

```ts
type WorkspaceRunAttachmentRead = {
  id: string; // UUID
  filename: string;
  mimeType: string | null; // schema field: mime_type
  sizeBytes: number; // schema field: size_bytes
  createdAt: string; // ISO datetime, schema field: created_at
};
```

**Validation and security notes**

- The storage adapter strips path components from the client filename before storage and response serialization.
- The public response does not include the storage URI, storage metadata, raw file bytes, credentials, hidden prompts, hidden reasoning, or raw tool payloads.
- Attachment metadata persisted for backend use may include size, purpose, evidence scope, and storage details, but those fields are intentionally not exposed by `WorkspaceRunAttachmentRead`.

#### `GET /api/v1/workspace/runs/{run_id}/stream`

Streams sanitized workspace run events for one workspace run owned by the current active user.

**Request**

- Authentication: required; caller must resolve through the current active user dependency before the SSE response is created.
- Ownership: `run_id` must identify a run whose flow belongs to the caller and whose `createdBy` matches the caller. Missing runs, runs attached to foreign flows, and runs created by another user all return `404 Not Found` before a stream is opened.
- Path parameters:
  - `run_id: UUID` — workspace run identifier.
- Headers:
  - Clients should send `Accept: text/event-stream`.

**Responses**

- `200 OK`: returns an SSE stream with `text/event-stream` content.
- `404 Not Found`: returned before streaming starts when the run does not exist or is not authorized for the current user. Foreign-resource cases intentionally use the same missing-run response.
- `422 Unprocessable Entity`: returned by FastAPI/Pydantic path validation when `run_id` is not a valid UUID path value.

**Stream response headers**

- `Cache-Control: no-cache`
- `X-Accel-Buffering: no`

**Stream event envelope shape**

Each yielded SSE item sets the SSE `event` field to the normalized event name and the SSE `data` field to a compact JSON envelope:

```ts
type WorkspaceRunStreamEnvelope = {
  event:
    | "session.promoted"
    | "run.created"
    | "run.branched"
    | "run.branch.created"
    | "run.status.updated"
    | "run.stage.updated"
    | "message.created"
    | "trace.event.created"
    | "guardrail.check.updated"
    | "approval.created"
    | "approval.resolved"
    | "memory.entry.created"
    | "ops.metric.updated"
    | "run.completed"
    | "run.failed";
  run_id: string; // UUID
  timestamp: string; // ISO datetime
  payload: Record<string, unknown>;
};
```

The first event is always a `run.created` snapshot for the verified run:

```ts
type WorkspaceRunCreatedStreamPayload = {
  id: string;
  flow_id: string;
  session_id: string | null;
  trace_id: string | null;
  title: string;
  status: "PENDING" | "RUNNING" | "BLOCKED" | "COMPLETED" | "FAILED";
  tenant_id: string | null;
  environment: string | null;
  scope: string | null;
  created_by: string | null;
  parent_run_id: string | null;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  completed_at: string | null;
  failed_at: string | null;
  metadata: Record<string, unknown>;
};
```

Persisted events then stream in ascending `sequence`/`createdAt` order. Persisted event envelopes use this payload shape:

```ts
type WorkspacePersistedRunEventStreamPayload = {
  id: string; // event UUID
  sequence: number;
  event_type: string; // original persisted event type
  actor: string | null;
  summary: string | null;
  payload: Record<string, unknown>;
  original_event?: string; // present when an unsupported event type is normalized to trace.event.created
};
```

**Event normalization**

Supported event names are passed through after normalizing case/separators. Known aliases such as `stage.updated`, `status.update`, `trace_event`, `guardrail.updated`, `metric.update`, `completed`, and `failed` map to the supported workspace event names above. Unknown event names stream as `trace.event.created` and include `original_event` in the persisted event payload.

**Redaction and stream security guarantees**

- Stream access is authorized before returning `EventSourceResponse`, so unauthorized callers receive an ordinary HTTP error instead of a partial stream.
- Every stream envelope is recursively redacted immediately before serialization.
- Sensitive key names are masked with `"[REDACTED]"` when they contain secret, credential, token, API key, password, private/hidden prompt, reasoning, raw tool payload/input/output, tool input, or tool output markers. The raw/tool/input-output detector also catches mixed key styles such as `raw_tool_input`, `rawToolOutput`, and `rawToolPayload`.
- Redaction applies to the initial run metadata snapshot and to each persisted event payload, including nested dicts, lists, and tuples.
- The stream contract does not expose hidden prompts, credentials, raw tool payloads, hidden reasoning, raw attachment contents, or unsanitized trace payloads.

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

### Final validation on 2026-06-03

Focused Agent Workspace frontend unit tests were run from `src/frontend`:

```bash
npm test -- --runInBand src/pages/AgentWorkspacePage/__tests__/RunSidebar.test.tsx src/pages/AgentWorkspacePage/__tests__/workspace-layout.test.tsx src/pages/AgentWorkspacePage/components/WorkspaceTopBar.test.tsx src/controllers/API/queries/workspace/__tests__/use-shared-workspace-hooks.test.ts src/controllers/API/queries/messages/__tests__/use-delete-sessions-playground.test.ts src/controllers/API/queries/messages/__tests__/use-get-sessions-routing.test.ts src/stores/__tests__/sessionManagerStore.test.ts
```

Result: passed, with 7 test suites and 38 tests passing. The broader Agent Workspace page suite was also run separately:

```bash
npm test -- --runInBand src/pages/AgentWorkspacePage/__tests__/index.test.tsx
```

Result: passed, with 1 test suite and 27 tests passing.

The focused Playwright Agent Workspace session-first suite was also attempted:

```bash
npx playwright test tests/core/features/agent-workspace-session-first.spec.ts --project=chromium
```

This command did not start the browser tests because the configured backend web server could not bootstrap: `uv` could not fetch `hypothesis==6.153.0` from PyPI after three retries (`tunnel error: unsuccessful`). This is a dependency/bootstrap environment limitation, not a Playwright assertion failure.

Frontend build was run from `src/frontend`:

```bash
npm run build
```

Result: passed. Vite emitted existing build warnings for mixed-unit Tailwind screens, static/dynamic imports that cannot be split, and large chunks.

Frontend typecheck was run from `src/frontend`:

```bash
npm run type-check
```

Result: failed with repo-wide TypeScript errors outside the Agent Workspace session-first files, beginning with `src/CustomNodes/GenericNode/__tests__/restore-dismissed-node.test.tsx` missing required `InputFieldType` fields and `src/CustomNodes/GenericNode/components/NodeDialogComponent/index.tsx` missing `showParameter`/`inspectionPanel` props for `ParameterRenderComponent`. These errors are unrelated to the Agent Workspace session-first changes.

Frontend lint was run from `src/frontend`:

```bash
npm run lint
```

Result: failed with repo-wide Biome diagnostics outside the Agent Workspace session-first files, beginning with an accessibility warning in `src/CustomNodes/GenericNode/components/NodeDescription/index.tsx`, console usage in `tests/utils/select-anthropic-model.ts` and `tests/utils/select-gpt-model.ts`, an unused catch variable in `tests/utils/upload-file.ts`, and many `noExplicitAny` diagnostics in `src/CustomNodes/GenericNode/**`. These diagnostics are unrelated to the Agent Workspace session-first changes.

## Session rename/delete ownership

- **Default Session is persistent in the UI.** The sidebar keeps a stable Default Session entry identified by a default session flag/id so users always have a prompt-ready fallback session.
- **Local/default session shells use `PENDING` as a UI placeholder.** The current frontend does not require or emit a separate `READY` lifecycle state for shells that have not yet been promoted to a backend run.
- **There is no `DEFAULT` session group in the current implementation.** Session groups are currently built as a single `TODAY` group for local/default and persisted sessions; Default Session is ordered first within `TODAY` instead of being placed in its own group.
- **Default Session cannot be renamed.** It is a product affordance rather than a user-created session, so the sidebar hides the rename action for that row.
- **Delete on Default Session means clear/reset.** The action clears or resets session state and selects Default Session instead of removing the Default Session row.
- **Every non-default session exposes rename and delete controls.** Rename opens an inline title editor; delete removes or delegates removal for that row while preserving the current sidebar layout.
- **Local sessions are managed locally.** Local, unpersisted session shells are renamed and deleted by `AgentWorkspacePage` state so `RunSidebar` only renders inline controls and routes actions through callbacks.
- **Persisted sessions are parent-owned.** Persisted session rename/delete actions are delegated to parent callbacks where backend query hooks, mutation loading state, and error alerts can be owned outside `RunSidebar`. Shared/public persisted-session callbacks use `source_flow_id` routes and treat AUTO_LOGIN/anonymous identity-gate failures as local-only persistence failures, not as permission to call owner/private routes.
- **Selected session deletion falls back to Default Session.** Removing the currently selected non-default session resets `selectedSessionId` to Default Session and clears `selectedRunId` so the main panel remains prompt-ready.
- **Refresh restores the last accessible selected run.** The selected session id and selected run id are stored per source flow under `agent-workspace:selected-session:{source_flow_id}` and `agent-workspace:selected-run:{source_flow_id}`. On reload, the UI restores that run only after shared sessions are fetched and reconciled, and only when the stored session/run still exists and the run remains accessible. Missing, not-found, or unauthorized stored runs fall back to Default Session.

## Step 7 production cleanup and final regression

### Production fixture cleanup after fixture move

- The Agent Workspace mock run/result data now lives under the test-only fixture path `src/frontend/src/pages/AgentWorkspacePage/__fixtures__/agentWorkspaceRunFixtures.ts`.
- Production Agent Workspace page/component/hook code no longer imports the mock run/result fixture module after the fixture move. The remaining fixture imports are limited to tests and component test files.
- Verification command:

```bash
cd /workspace/JAI && rg "__fixtures__|MOCK_AGENT_WORKSPACE_RUN|mockWorkspace|mock.*Run|mock.*Result" src/frontend/src/pages/AgentWorkspacePage -g '!**/__tests__/**' -g '!**/*.test.*' -g '!**/__fixtures__/**'
```

Result: passed with no output, confirming no production Agent Workspace source files import the moved mock run/result fixtures.

### Historical final regression command results on 2026-06-05 (superseded by Step 7 final validation on 2026-06-07)

#### Focused Agent Workspace Jest regression

```bash
cd src/frontend && npm run test -- src/pages/AgentWorkspacePage/__tests__/index.test.tsx src/pages/AgentWorkspacePage/__tests__/RunSidebar.test.tsx src/pages/AgentWorkspacePage/__tests__/workspace-layout.test.tsx src/pages/AgentWorkspacePage/__tests__/conversation-components.test.tsx src/pages/AgentWorkspacePage/__tests__/trace-console-inspector.test.tsx
```

Result: passed, exit status `0`.

Evidence:

- `Test Suites: 5 passed, 5 total`
- `Tests: 157 passed, 157 total`
- `Snapshots: 0 total`
- `Time: 20.544 s`
- Jest matched all five requested Agent Workspace test files.
- npm emitted the environment warning `Unknown env config "http-proxy"`; this did not affect the test result.

#### Frontend production build

```bash
cd src/frontend && npm run build
```

Result: passed, exit status `0`.

Evidence:

- Vite completed the production client build with `✓ built in 1m 51s`.
- Existing build warnings were emitted for mixed-unit Tailwind `screens` configuration, modules that are both statically and dynamically imported, and chunks larger than `500 kB` after minification.
- npm emitted the environment warning `Unknown env config "http-proxy"`; this did not affect the build result.

#### Repository-wide frontend format check

```bash
cd src/frontend && npm run check-format
```

Result: failed, exit status `1`.

Concise evidence for remaining repository-wide issues:

- Biome checked `2112` files and reported `1193` errors plus `179` warnings.
- Representative format failures: `src/App.tsx` and `tests/utils/add-new-user-and-loggin.ts` would be reformatted.
- Representative lint failures surfaced during the check: `tests/utils/select-anthropic-model.ts:20` and `tests/utils/select-gpt-model.ts:20` use `console.log`; `tests/utils/upload-file.ts:50` has an unused catch variable; `src/CustomNodes/GenericNode/__tests__/restore-dismissed-node.test.tsx:18` and `src/CustomNodes/GenericNode/components/ListSelectionComponent/index.tsx:16` use explicit `any`.
- Biome stopped detailed reporting at the configured diagnostics limit and reported `Diagnostics not shown: 1352`.
- npm emitted the environment warning `Unknown env config "http-proxy"`; the failure itself is from repository-wide Biome diagnostics.

#### Repository-wide frontend lint

```bash
cd src/frontend && npm run lint
```

Result: failed, exit status `1`.

Concise evidence for remaining repository-wide issues:

- Biome checked `2112` files and reported `1084` errors plus `179` warnings.
- Representative failures: `src/CustomNodes/GenericNode/components/NodeDescription/index.tsx:194` has `lint/a11y/noStaticElementInteractions`; `src/CustomNodes/GenericNode/__tests__/restore-dismissed-node.test.tsx:18` and `src/CustomNodes/GenericNode/components/ListSelectionComponent/index.tsx:16` have `lint/suspicious/noExplicitAny`; `src/CustomNodes/GenericNode/components/ListSelectionComponent/index.tsx:9` has unused imports; `tests/utils/select-anthropic-model.ts:20`, `tests/utils/select-gpt-model.ts:20`, and `tests/utils/upload-file.ts:50` have existing utility-file diagnostics.
- Biome stopped detailed reporting at the configured diagnostics limit and reported `Diagnostics not shown: 1243`.
- npm emitted the environment warning `Unknown env config "http-proxy"`; the failure itself is from repository-wide Biome lint diagnostics.

#### Repository-wide frontend type check

```bash
cd src/frontend && npm run type-check
```

Result: failed, exit status `2`.

Concise evidence for remaining repository-wide issues:

- TypeScript reported `Found 282 errors in 96 files`.
- Representative failures: `src/CustomNodes/GenericNode/__tests__/restore-dismissed-node.test.tsx:292` has a `TS2739` missing required `InputFieldType` fields; `src/CustomNodes/GenericNode/components/NodeDialogComponent/index.tsx:256` has a `TS2739` missing `showParameter` and `inspectionPanel` props for `ParameterRenderComponent`; `src/CustomNodes/GenericNode/components/NodeDialogComponent/index.tsx:268` has a `TS2352` cast warning/error for `InputFieldType` to `{ disabled: boolean }`; `src/CustomNodes/GenericNode/components/NodeInputField/index.tsx:190` has a `TS2741` missing `inspectionPanel` prop; `src/CustomNodes/GenericNode/components/outputModal/index.tsx:35` has a `TS2339` access to `message` on `OutputLogType | LogsLogType[]`.
- npm emitted the environment warning `Unknown env config "http-proxy"`; the failure itself is from repository-wide TypeScript errors.

### Final manual acceptance checklist

| Requested item                                                                                                                              | Status | Evidence                                                                                                                                               |
| ------------------------------------------------------------------------------------------------------------------------------------------- | ------ | ------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Edit `docs/jai/agent-workspace-ui-layout.md`.                                                                                               | Pass   | This Step 7 section was appended to the Agent Workspace UI layout document.                                                                            |
| Add a final “Step 7 production cleanup and final regression” section.                                                                       | Pass   | This section is titled `Step 7 production cleanup and final regression`.                                                                               |
| Document that production Agent Workspace no longer imports mock run/result fixtures after the fixture move.                                 | Pass   | The production fixture cleanup note records the moved fixture location and the no-output production import search.                                     |
| Record the exact focused Agent Workspace Jest command result.                                                                               | Pass   | The focused Jest command passed with exit status `0`, `5` suites passed, and `157` tests passed.                                                       |
| Record the exact frontend build command result.                                                                                             | Pass   | The frontend build passed with exit status `0` and Vite reported `✓ built in 1m 51s`.                                                                  |
| Record the exact frontend format command result.                                                                                            | Pass   | The frontend format check failed with exit status `1`; representative repository-wide Biome format/lint evidence is listed above.                      |
| Record the exact frontend lint command result.                                                                                              | Pass   | The frontend lint check failed with exit status `1`; representative repository-wide Biome lint evidence is listed above.                               |
| Record the exact frontend type-check command result.                                                                                        | Pass   | The frontend type-check failed with exit status `2`; representative repository-wide TypeScript evidence is listed above.                               |
| If repository-wide lint/type/format failures remain, include command, exit status, and concise evidence naming representative files/errors. | Pass   | `npm run check-format`, `npm run lint`, and `npm run type-check` include failing command, exit status, totals, and representative file/error evidence. |
| Final manual acceptance checklist includes pass/fail/blocked status for each requested item.                                                | Pass   | This checklist records status and evidence for every requested item.                                                                                   |

## Historical Agent Workspace TopBar/Run/Stop validation on 2026-06-07 (TopBar-specific; not Step 7 final validation)

### Static contract review

- `WorkspaceTopBar` remains presentational but owns the always-visible Run, Stop, Refresh, Scope Lock, Approvals, and Notifications action surfaces. It delegates behavior through page-owned handlers rather than importing API hooks directly.
- `RunHeader` owns only Branch, Export, and More-menu mutations. The always-visible top-bar controls listed above stay out of the header action set.
- TopBar Run and chat composer Send share the same prompt execution path through the page-level `WorkspacePromptComposer`. The TopBar calls `submitPrompt("topbar")`; the composer calls `submitPrompt("composer")`; both paths then call the same `handleSubmitPrompt` and `executeSharedPromptExecution` implementation.
- Stop is intentionally two-stage. It first handles an in-flight local create-run or post-message HTTP request with a local `AbortController` abort. If no local request is in flight and the selected persisted run is `PENDING`, `RUNNING`, or `BLOCKED`, Stop calls the persisted run cancel/soft-stop endpoint. Completed and failed runs keep Stop disabled in the UI and are also rejected by the backend as terminal.
- Persisted-run Stop is a soft persisted-state transition, not a proven worker/task kill. The backend persists `FAILED` with safe cancellation metadata and emits a `run.failed` event for existing stream/reducer compatibility unless a real execution-layer cancellation handle is added later.
- TopBar Refresh currently refreshes the lightweight TopBar summary, messages, and the current active tab data. It does not necessarily refetch full run detail unless that query is explicitly wired into the refresh path.
- TopBar Approvals opens the Inspector Overview tab because `BlockedSection` owns the visible approval actions (`Approve`, `Deny`, and `Review`). Do not route this action to Guardrails unless approval buttons move under a documented approval-specific contract.
- Scope Lock remains a safe run metadata/display flag patched through `PATCH /api/v1/workspace/runs/{run_id}`. It does not switch the active evidence, memory, tenant, or execution scope. It is disabled for local shells/no `runId`, stays disabled while the PATCH mutation is pending, and any PATCH failure rolls back the optimistic UI state before showing a user-visible Scope Lock-specific error.
- Notification badges represent attention counts from TopBar summary/display data. They must not be described as unread counts unless a real per-user read-state model is added. A standalone notifications summary API remains optional and is only needed for a dedicated bell list or drawer.

### Targeted frontend verification (historical TopBar-specific)

The command results in this TopBar/Run/Stop section are scoped historical evidence. For current Step 7 final validation, use the `Step 7 final validation for TraceConsoleBar / run stream on 2026-06-07` subsection above.

```bash
cd src/frontend
npm test -- AgentWorkspacePage WorkspaceTopBar WorkspacePromptInput workspaceRunEventsReducer
```

Result on 2026-06-07: passed (`16` suites, `318` tests).

```bash
cd src/frontend
npm test -- use-shared-workspace-hooks use-post-create-run
```

Result on 2026-06-07: passed (`2` suites, `26` tests). This covers the workspace API hooks touched by the run creation, post-message, cancel hook, TopBar refresh, and shared workspace work.

### Frontend repository-wide checks

```bash
cd src/frontend
npm run build
```

Result on 2026-06-07: passed. Vite completed the production build; warnings were limited to existing Tailwind mixed-unit screen variants, dynamic/static import chunking notes, and large chunk size warnings.

```bash
cd src/frontend
npm run lint
```

Result on 2026-06-07: failed on pre-existing repository-wide Biome findings outside the Agent Workspace work area. Representative failures include `src/CustomNodes/GenericNode/components/NodeDescription/index.tsx` (`lint/a11y/noStaticElementInteractions`), Playwright helper `console.log` usage in `tests/utils/select-anthropic-model.ts` and `tests/utils/select-gpt-model.ts`, and numerous existing `noExplicitAny` diagnostics in generic-node components/tests.

```bash
cd src/frontend
npm run type-check
```

Result on 2026-06-07: failed on existing repository-wide TypeScript errors outside the Agent Workspace work area. Representative failures include GenericNode test fixture shape mismatches, missing `inspectionPanel` props in generic node parameter components, and existing type errors in dropdown/component tests. The command was run with a shell timeout guard because the configured script runs `tsc --noEmit --pretty --project tsconfig.json && vite`.

### Manual scenario checklist status

The code paths needed for the requested scenarios were statically verified, but no browser session was launched in this validation pass. The checklist remains:

| Scenario                                                              | Status           | Notes                                                                                                                 |
| --------------------------------------------------------------------- | ---------------- | --------------------------------------------------------------------------------------------------------------------- |
| Open public shared Agent Workspace page.                              | Not manually run | Covered indirectly by shared workspace route/hook tests.                                                              |
| Default Session visible.                                              | Not manually run | Covered by AgentWorkspacePage focused tests.                                                                          |
| Type prompt and click chat Send.                                      | Not manually run | Composer path covered by focused Jest tests and shared execution-path review.                                         |
| Type prompt and click TopBar Run.                                     | Not manually run | TopBar path covered by focused Jest tests and shared execution-path review.                                           |
| Confirm both create/promote run identically from local shell.         | Not manually run | Static review confirms shared frontend execution path; backend/frontend tests cover initial context preservation.     |
| Select persisted run, send follow-up via chat Send.                   | Not manually run | Covered by post-message focused tests.                                                                                |
| Select persisted run, send follow-up via TopBar Run.                  | Not manually run | Shares the same composer submit path as chat Send.                                                                    |
| Trigger Stop during in-flight create-run.                             | Not manually run | Static review confirms active create-run requests are aborted locally.                                                |
| Trigger Stop during in-flight post-message.                           | Not manually run | Static review confirms active post-message requests are aborted locally.                                              |
| Trigger Stop on active persisted run if cancel API exists.            | Not manually run | Covered by frontend cancel hook tests and backend cancel API/service tests.                                           |
| Confirm terminal runs disable Stop.                                   | Not manually run | Static review confirms frontend terminal disable state; backend tests confirm terminal cancel returns conflict.       |
| Toggle scope lock.                                                    | Not manually run | Covered by patch-run path and docs; scope lock is metadata only.                                                      |
| Refresh TopBar summary, messages, and current active tab data.        | Not manually run | Covered by TopBar focused tests and backend TopBar API tests; full run detail is not implied unless explicitly wired. |
| Open approvals/notifications.                                         | Not manually run | Covered by TopBar focused tests.                                                                                      |
| Confirm stream updates still reconcile run status and sidebar status. | Not manually run | Covered by `workspaceRunEventsReducer` focused tests.                                                                 |

### Run export UI and QA preview

Persisted Agent Workspace runs expose an **Export** button in the RunHeader. Local shells do not render export controls because there is no backend `workspace_run` id to export. Clicking Export opens a small format menu with **Export JSON** and **Export Markdown**. The UI calls the run-scoped export endpoint with `format=json` or `format=markdown`, disables export while the request is in flight, and then uses the browser blob-download path for the returned payload.

After a successful export the RunHeader shows `Export completed` and a safe QA summary of the response (format, byte size, safe section count where available, and whether restricted preview content was hidden). The summary never renders payload values or sensitive field names such as secrets, passwords, tokens, API keys, credentials, private prompts, hidden reasoning, or raw tool input/output. If the browser automation environment cannot observe the native download event, this safe summary is the verification surface for export and redaction behavior.

Failures show `Export failed: <safe message>` inline and through the normal alert store. If an error message itself appears to include sensitive markers, the UI replaces it with a generic hidden-details message.

## Responsive workspace behavior

The Agent Workspace shell is viewport-bound: the root keeps `h-screen w-screen overflow-hidden`, and each flex row/column participating in the layout carries `min-h-0` and `min-w-0` so scroll is owned by panels instead of the document.

### Breakpoints

- **`>= 1280px` (`xl`)**: the run sidebar, conversation main panel, and inspector panel are visible in one row. Sidebar and inspector resize handles are available, and the main panel remains `min-w-0 flex-1` so long tab rows or trace content cannot push it off-canvas.
- **`1024px–1279px` (`lg` to below `xl`)**: the sidebar remains visible as the left column. The inspector is collapsed out of the row and is opened through the **Open inspector** trigger in the responsive access row. This prevents the inspector from compressing the conversation and prompt composer at tablet-landscape widths.
- **`768px–1023px` (`md` to below `lg`)**: the conversation is the primary column. The sidebar is opened as an overlay drawer through **Open runs**, and the inspector is opened as an overlay drawer through **Open inspector**. Neither supporting panel disappears without a reopen trigger.
- **`< 768px`**: the workspace behaves as a single-column conversation surface. Runs and inspector remain accessible through the same overlay triggers, and overlays are constrained with viewport-relative widths so they do not create global horizontal scroll.

### Overflow ownership

- The shell and layout rows never allow document-level horizontal scrolling.
- The sidebar filter row remains no-wrap (`flex-nowrap`); if labels exceed available width, the filter container scrolls horizontally inside the sidebar only.
- `WorkspaceTopBar` and `TraceConsoleBar` use internal horizontal scrolling for chip/tab rows, so expanded trace content does not widen the page.
- The prompt composer is a fixed-height, non-shrinking region above the trace console. Trace expansion is clamped by height limits and the composer remains visible and usable.

## Final regression pass — 2026-06-10

This pass did not add UI features. It revalidated the existing Agent Workspace fixes against the release-blocking regression list and documents the current contract for follow-up manual browser verification.

### Validated UI behavior

- First prompt promotion remains two-step and single-submit: create the shared run without `initialMessage`, then send the prompt once through `/messages/stream` after the returned `runId` is bound to the existing sidebar `sessionId`.
- The center conversation renders only safe user/assistant transcript text. Structured JSON, tool/status/debug/trace blocks, and raw stream payloads stay out of the chat transcript and belong in Trace/Raw diagnostic surfaces.
- `RunMainPanel` contains the run header, conversation, composer, and bottom `TraceConsoleBar`; Overview, Guardrails, Evidence, Trace, Memory, and Ops navigation remains owned by the Inspector panel rather than the center panel.
- Local shells and no-run selections keep run-scoped queries disabled. Attachments also remain disabled until a persisted `runId` exists.
- Persisted runs and messages remain query-backed and refetchable, with first user prompts deduped by session/user/text so refreshes do not show both the optimistic and persisted first message.
- Inspector sections continue to render API-backed normalized data, loading/error/empty copy, or local-shell copy; active Inspector tabs must not render static demo/mock data.
- TraceConsole tab, collapsed state, and height remain independent page state and are not coupled to Inspector tab/width state.
- Export actions use the run export endpoint for JSON/Markdown; memory export uses a separate sanitized JSON endpoint and must not infer redacted values.
- Attachment display uses sanitized basenames and safe metadata only; upload payloads include the selected valid evidence scope id when available.
- Evidence Scope selection treats the backend `id` UUID from `GET /api/v1/workspace/evidence-scopes` as the only sendable authority. Options without a UUID `id` remain visible but disabled with a reason as unavailable/context-only, and prompt payloads omit `evidenceScopeId` unless the selected option came from the endpoint and passed UUID validation. Test/dev mock data should include a selectable UUID-backed option in happy paths, while still showing no-UUID run-derived options as disabled context. The composer does not default to textual scopes such as `finance_curated`; it starts empty unless the selected run maps to a selectable UUID scope. First-prompt shared run creation still omits `evidenceScopeId`; the selected UUID is sent only in the subsequent `/messages/stream` request.
- Scope Lock remains a persisted-run-only patch action and local shells keep the action disabled to avoid unhandled 403s.
- Sidebar search and status filter are server-backed for shared sessions and reset pagination; local fallback filtering applies the same predicates.
- Narrow 1024×768 layouts rely on flex `min-h-0`/`min-w-0`, capped inspector/sidebar widths, and resizable TraceConsole bounds rather than viewport-height calc hacks.
- Message timestamps render in browser-local `YYYY-MM-DD HH:mm:ss`, while structurally invalid timestamps remain unchanged.
- Markdown-like content is rendered as React text nodes, not injected HTML, so `javascript:` links/scripts are not executed by the conversation renderer.
- Unknown/random workspace URLs continue through the generic shared-flow unavailable path instead of exposing owner/private workspace details.

### Regression command results

- `cd src/frontend && npm run test -- src/pages/AgentWorkspacePage` ✅ passed: 28 suites, 635 tests.
- `cd src/frontend && npm run test -- src/controllers/API/queries/workspace` ✅ passed: 4 suites, 59 tests.
- `cd src/frontend && npm run lint` ⚠️ failed before AgentWorkspacePage-specific diagnostics with existing repository-wide Biome diagnostics outside this pass, including `src/CustomNodes/GenericNode/components/NodeDescription/index.tsx:194 lint/a11y/noStaticElementInteractions`, Playwright `noConsole`, GenericNode test `noExplicitAny`, and ListSelection unused/`any` diagnostics. No AgentWorkspacePage-related lint failure was observed in the emitted diagnostics.
- `cd src/frontend && npm run type-check` ⚠️ failed with existing repository-wide TypeScript diagnostics outside this pass, including GenericNode `TS2739` fixture shape errors, `NodeDialogComponent` missing `showParameter`/`inspectionPanel`, `NodeInputField` missing `inspectionPanel`, and dropdown test prop-shape errors. No AgentWorkspacePage-related type-check failure was observed in the emitted diagnostics.
- `cd src/frontend && npm run build` ✅ passed with existing Vite/Tailwind chunk-size and mixed-screen-unit warnings.

## Workspace attachment chips — 2026-06-16

Pending file chips keep separate fields for `attachmentId`, `filePath`, original display `name`, MIME type, and byte size. The UI displays only the sanitized original filename. Prompt submission uses `filePath` for runtime `files[]`; attachment IDs are retained only for audit/display correlation and must never be shown as filenames or sent as runtime file references.

## Step 10 session title behavior

Conversation sidebars and Playground session controls must treat the session id as a stable routing/query key and the title as display-only metadata. Renaming a session updates the title shown to the user but keeps selection, message queries, and run overlays keyed by the original session id. If an older session has no display title metadata, the UI falls back to displaying the stable session id. The synthetic default session remains present after delete/clear, with id equal to the virtual flow id and title `Default Session`.

## Step 12 validation note

The main panel validation keeps the page-level `RunMainPanel` as layout-only composition while the conversation timeline, timestamp display formatting, sender display-name resolution, and file-chip rendering live in `features/conversation`. `WorkspaceConversationThread` remains the Agent Workspace adapter over the shared timeline. Required conversation component coverage passes, and the production build succeeds; the broader Agent Workspace page suite still has stream/cache failures documented in the conversation sync plan.

## Review hardening coverage — 2026-06-17

Added frontend coverage for the UI-facing conversation sync boundaries: canonical conversation identity/default title, anonymous ClientConversationStore cross-surface sync, stable display-title/session-id behavior, runtime file path normalization, and static feature/page import boundaries. `RunMainPanel` remains a page layout shell; hardening tests assert it does not use run-message queries as the primary conversation timeline source.

## Review follow-up hardening — 2026-06-17

Follow-up tests now verify markdown/code rendering for JSON fenced blocks and `status`/`data` tables, keep normal assistant prose visible when it merely mentions control/debug words, and confirm stream reducer removal/error handling for the conversation-first timeline. The related Agent Workspace hook tests now pass with virtual-flow Default Session expectations and the real `uuid.v5.DNS` mock shape.

## 2026-06-17 validation note

The Main Panel remains conversation-first: stream events should update the shared conversation message cache while WorkspaceRun detail/topbar/events remain overlay caches. Local validation still shows the AgentWorkspacePage integration test harness has 19 visibility/`act(...)` failures around these mocked cache updates, so the page suite is not locally green yet.

## Workspace conversation sync fix pass — 2026-06-17

Branch `codex/workspace-conversation-sync-ui-dev` is based on local ui-dev-equivalent head `152a8236`. This pass keeps the Main Panel conversation-first: WorkspaceRun data remains overlay state, while stream events update the shared conversation cache by exact stable session id. The upload-button files were not changed and the focused upload-button test passes, preserving the recent tooltip/title/aria-label and disabled click-guard behavior. Trace enum/migration/query files were not touched.

UI-facing behavior changes are limited to synchronization correctness: anonymous/AUTO_LOGIN no-run submissions now render a completed assistant unavailable message instead of an empty streaming bubble, and ClientConversationStore snapshots react to same-count text replacements through a revision counter rather than timestamp churn. Focused conversation and agent-workspace tests pass; the large AgentWorkspacePage integration suite still requires a reliable green run before final merge confidence.

## Conversation sync blocker follow-up — 2026-06-17

The AgentWorkspacePage integration suite now passes locally (221 tests) after aligning the test harness with conversation-first behavior. Same-tab anonymous conversation updates no longer depend on browser `storage` events or BroadcastChannel loopback; the client store has local per-flow listeners and side-effect-free session snapshot peeks. Anonymous/AUTO_LOGIN no-run execution is still a documented temporary unavailable-message path, not a public-build adapter. Upload-button and trace enum persistence files were preserved untouched.

## Conversation spacing, typography, and unresolved route behavior — 2026-06-17

- Conversation spacing and markdown typography are intentionally tuned for a readable chat transcript: message bodies use comfortable vertical rhythm, markdown paragraphs/lists/tables/code blocks stay visually grouped inside the centered conversation column, and fenced-code/table content renders as safe React text/markdown output rather than injected HTML.
- File chips and upload metadata remain visually subordinate to message text. Chips use sanitized display names and compact metadata so upload evidence does not crowd the main transcript or leak runtime file paths.
- Invalid route behavior is not product-confirmed as a final UX decision. Until product confirms otherwise, random/private/malformed workspace URLs continue to use the generic shared-flow unavailable fallback so the UI does not leak owner/private flow existence or switch this public/shared route to owner/private workspace semantics.

## Composer tools menu

The Agent Workspace composer keeps the footer minimal to avoid horizontal overflow. The footer shows only a single `+` tools button, `Entry`, and `Send`/`Stop`; attachment chips and secondary controls must not return to the footer row. The `+` trigger opens a composer tools popover with dialog semantics (`aria-haspopup="dialog"`, `aria-expanded`, `role="dialog"`, and `aria-label="Composer tools"`) because the popover contains normal interactive form controls rather than menu items. Escape and outside-click dismiss the popover, and keyboard users can tab through the normal button, checkbox, and select controls.

In this iteration, **Attach files** and **AI rename session** are enabled in the tools popover. **Attach files** remains a normal button that opens the hidden file input; it is not a menuitem. Evidence scope and Agent selection controls are intentionally hidden from both the footer and the tools popover, while their state and payload plumbing remain in place for future reactivation.

### Attachment tray

Selected files are displayed in a dedicated tray between the textarea and footer. File chips should never be rendered inside the footer row. The tray is bounded to an in-composer scroll area with enough vertical room for failed upload chips, including their inline error and Retry action, and wraps/scrolls independently so adding files does not widen the footer or clip the textarea/footer inside the fixed composer height.

### AI rename controls

AI session rename remains a UI-only composer option backed by the existing title-generation payload shape. The tools popover contains the AI rename toggle, and the model selector appears only inside that popover while AI rename is enabled. Missing, failed, stale, or unavailable model state does not block `Send`; the composer includes `sessionDisplayTitleGeneration: { enabled: true, provider, name }` only when AI rename is enabled, a model is selected, and that model is available. This refactor does not change backend title-generation schema or the `sessionDisplayTitleGeneration` request contract.

Requirement source: Confluence page "Agent Workspace AI Session Title Generation Requirement" (https://diagonalmatrix.atlassian.net/wiki/spaces/~607b3988852e71006cc090a3/pages/348454915/Agent+Workspace+AI+Session+Title+Generation+Requirement).

### Future tools

Evidence scope and Agent controls are guarded by disabled composer tool flags in `WorkspacePromptInput.tsx`:

- `SHOW_WORKSPACE_COMPOSER_SCOPE_TOOL`
- `SHOW_WORKSPACE_COMPOSER_AGENT_TOOL`

Re-enable these controls only when product requirements confirm that they should be user-facing in the Workspace composer. Until then, do not expose Select evidence scope or Select agent in either the compact footer or the `+` tools menu; preserve the existing state and payload plumbing so defaults and future reactivation continue to work.
