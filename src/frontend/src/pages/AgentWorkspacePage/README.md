# AgentWorkspacePage

JAI Agent Workspace for `/workspace/:id/`.

## Current frontend scope

`AgentWorkspacePage` currently targets public/shared flow URLs only. `useAgentWorkspaceInitialization` owns route flow initialization: it fetches the flow with `public: true`, preserves the selected-flow store and document-title side effects, requires `flow.access_type === "PUBLIC"`, and navigates away for private, missing, non-public, or flows without both workspace input and output nodes.

The backend has owner/private workspace routes for owned flow ids, but this page is not wired to the owner/private session list/create/rename/delete hooks yet. Future private workspace support should add separate frontend routing and explicitly use the owner/private hooks instead of overloading this shared/public page.

## Composition boundary

`src/pages/AgentWorkspacePage/index.tsx` is intentionally kept as the route-level composition entry point. It delegates the existing Agent Workspace wiring to `AgentWorkspacePageContainer` so future behavior-preserving hook extractions can keep route registration stable while reducing the implementation module in reviewable steps. The container preserves the same public/shared route access checks, local-shell promotion flow, stream handling, and cache invalidation contracts described below.


## Architecture overview

### Route ownership and access boundary

`/workspace/:id/` is owned by `AgentWorkspacePage` and remains a public/shared workspace route. `routes.tsx` mounts it under `ContextWrapper` and `PlaygroundAuthGate`; `useAgentWorkspaceInitialization` then fetches the route id with `public: true`, requires a `PUBLIC` flow with both workspace input and output nodes, and redirects invalid/private/missing flows away. Do not change this route to owner/private workspace semantics or call owner/private session APIs from this page.

### High-level component tree

```text
/workspace/:id/
└── ContextWrapper
    └── PlaygroundAuthGate
        └── AgentWorkspacePage
            └── AgentWorkspacePageContainer
                ├── RunSidebar
                ├── WorkspaceTopBar
                ├── RunMainPanel
                │   ├── RunHeader
                │   ├── WorkspaceConversationThread (feature-owned)
                │   ├── WorkspacePromptInput (feature-owned)
                │   └── TraceConsoleBar
                │       ├── TraceConsoleHeader
                │       ├── TraceTimeline
                │       ├── TraceRawEvents
                │       ├── TraceGuardrailsView
                │       └── TraceRetriesView
                └── RunInspectorPanel
                    ├── InspectorTabs
                    ├── CurrentRunSection / BlockedSection
                    ├── EvidenceSection / GuardrailsSection
                    ├── TraceSummarySection
                    ├── MemorySection / OpsSection
                    └── UncertaintySection / ToolChoiceCard
```

### Hook responsibilities

- `useAgentWorkspaceInitialization` owns route-flow loading, public/shared validation, selected-flow store side effects, document title, and invalid-workspace signaling.
- `useWorkspaceSessions` owns selected session state, persisted shared-session pages, local shells, local-only identity-gated fallback, search/status filtering, pagination, and optimistic rename/delete rollback.
- `useWorkspaceRunSelection` derives selected-run state from the selected sidebar session and owns run detail, topbar, and message query enablement.
- `useWorkspacePromptExecution` owns local-shell promotion, `/messages/stream` submission, duplicate in-flight promotion guards, frontend aborts, and persisted soft-cancel dispatch.
- `useWorkspaceInspectorData` owns Inspector tab state, Inspector-only run-scoped queries, normalized section data, retry handlers, and tab warning dots.
- `useWorkspaceTraceConsoleData` owns bottom TraceConsole tab/collapse state, TraceConsole query enablement, console-only lazy queries, and the console display model.
- `useWorkspacePanelLayout` owns persisted desktop panel widths, resize handles, and responsive drawer state.
- `useWorkspacePromptComposer` owns editable prompt text, pending file chips, selected evidence scope/agent, and success/failure reset semantics.

### Local shell to persisted run promotion

Default Session and New Run rows start as local shells. They provide an immediate selected target without creating backend state. On the first successful prompt, `useWorkspacePromptExecution` calls the shared create-run endpoint with only `sourceFlowId`, `sessionId`, and `title`; prompt text, files, selected evidence scope, and agent name are sent afterward to the run message stream endpoint. The returned run id is attached to the existing local shell so the stable sidebar session id is preserved. If shared persistence is identity-gated or unavailable, the shell stays local and the prompt remains retryable.

### Prompt streaming flow

After a run id exists, prompt execution posts to `POST /api/v1/workspace/runs/{run_id}/messages/stream`. The stream parser accepts standard SSE fields (`event`, `data`, `id`) and legacy JSON/newline chunks, then passes normalized events to the conversation/run-event reducers. Optimistic user messages may render immediately, but persisted server messages replace/dedupe them by session/user/text so the same first prompt is not shown twice. Raw diagnostics from stream events are used for status/cache updates and trace surfaces, not promoted into the center transcript.

### Stop and cancel behavior

Stop is intentionally two-layered. If a create-run or message-stream request is active, Stop aborts the frontend `AbortSignal` and refreshes the affected run data when needed. If no frontend request is in flight and the selected persisted run is cancellable (`PENDING`, `RUNNING`, or `BLOCKED`), Stop calls the workspace cancel endpoint. The current API has no `CANCELLED` lifecycle status, so soft cancel is represented as `FAILED` with cancellation metadata until the backend contract changes.

### Inspector vs TraceConsole data separation

Inspector data and bottom TraceConsole data are separate even when they hit related trace/guardrail/ops endpoints. `useWorkspaceInspectorData` enables queries based on the active Inspector tab and feeds normalized section state into `RunInspectorPanel`. `useWorkspaceTraceConsoleData` enables queries based on bottom console expansion and active console tab. Keep the surfaces independent so opening/collapsing TraceConsole cannot change Inspector fetch behavior, tab dots, or normalized section state.

### Test strategy

- Page-level Jest tests cover route initialization, public/shared access semantics, local shell persistence, prompt promotion, streaming reconciliation, stop/cancel, and cache refresh behavior.
- Hook tests under `src/features/agent-workspace/hooks` cover extracted session, run-selection, prompt-execution, panel-layout, Inspector, and TraceConsole orchestration.
- Component tests cover `RunSidebar`, feature-owned `WorkspacePromptInput`, `RunMainPanel`, `WorkspaceTopBar`, Inspector tabs/sections, and TraceConsole/Inspector separation.
- Reducer/normalizer tests cover stream event compatibility, tab dots, evidence/guardrails/memory/ops normalization, topbar summary mapping, and run-status helpers.
- Workspace API hook tests cover shared-session/create-run/patch/cancel hook contracts; Playwright coverage exercises session-first shared workspace flows.


### Diagnostics identifiers

Diagnostics, support links, and API calls must use the persisted workspace run UUID returned as `runId`. `RUN-*` strings are display-only labels for users and must not be used as route params, cache keys that imply authority, or backend lookup identifiers.

### Known API contract assumptions

- Public/shared route flow initialization uses `useGetFlow({ public: true })`; owner/private workspace support must be a separate route/hook contract.
- Shared session list requests use `/api/v1/workspace/shared/flows/{source_flow_id}/sessions` with `q`, `status`, `limit`, and `cursor`.
- Shared run creation sends only `sourceFlowId`, `sessionId`, and `title`.
- Prompt execution uses `/api/v1/workspace/runs/{run_id}/messages/stream` after run persistence.
- Run attachments require a persisted `runId`; local shells must never upload.
- Evidence scope selection sends only UUID-backed `evidenceScopeId` values.
- SSE producers may emit standard SSE blocks or legacy JSON/newline chunks; unknown event names must remain non-fatal.
- Cancel currently returns failed/cancellation metadata rather than a `CANCELLED` status.

## Workspace contracts

Shared Agent Workspace UI contracts live under `src/features/agent-workspace/contracts/` so page orchestration, hooks, and presentational children can reference the same behavior-preserving type definitions without changing workspace endpoint contracts. `workspaceUiTypes.ts` owns domain UI types such as sidebar session models, local-shell markers, run filters, inspector tabs, trace console tabs, persisted selection state, and run action metadata. `workspaceRunEvents.ts` owns stream event envelopes, canonical event names, reducer outputs, and discriminated stream-event shapes while preserving unknown event payload handling for backend/SSE schema compatibility.

Pure Agent Workspace session and run-status helpers live under `src/features/agent-workspace/utils/`. `workspaceSessionMappers.ts` owns backend shared-session-to-sidebar mapping, local-shell/default-session predicates, filter-to-status conversion, selected-run derivation, and delete fallback selection. `workspaceRunStatus.ts` owns run lifecycle label fallback and cancellability checks. Keep these utilities React-free so page refactors can move orchestration without changing API hooks, route access semantics, or rendered output.


Session state orchestration is centralized in `src/features/agent-workspace/hooks/useWorkspaceSessions.ts`. The hook owns selected session state, local shell sessions, shared-session loading/pagination, local-only fallback after shared identity gates, optimistic session rename/delete rollback, and sidebar-ready session grouping. Keep endpoint usage in the existing workspace API hooks; the page should consume this hook instead of reimplementing shared-session persistence logic.

Run selection and run-scoped query orchestration are centralized in `src/features/agent-workspace/hooks/useWorkspaceRunSelection.ts`. The hook derives the effective selected run from the selected sidebar session, classifies none/default/local-shell/persisted-run states, and owns the existing run detail, topbar, and message query enablement rules. TraceConsole event/trace query enablement belongs to `src/features/agent-workspace/hooks/useWorkspaceTraceConsoleData.ts`. Keep prompt execution and mutation/cache invalidation behavior outside these hooks so local-shell promotion and `/messages/stream` execution remain page/prompt-execution responsibilities.

Panel layout orchestration is centralized in `src/features/agent-workspace/hooks/useWorkspacePanelLayout.ts`. The hook owns the persisted sidebar and inspector widths, desktop resize-handle pointer state, and responsive drawer open/close state while preserving the existing localStorage keys, breakpoint classes, and drawer width caps used by `AgentWorkspacePage`.

## Current session contract

The workspace is session-first. A visitor always has a visible session target before
any backend-backed run exists, and persistence depends on whether Langflow can
associate the visitor with a real authenticated identity.

- **Default Session starts local.** The default session is a stable local shell that
  exists until the user submits the first prompt. It gives the UI a durable selected
  session without creating backend state prematurely. The current UI represents
  this local/default shell with `PENDING` as a placeholder lifecycle status; it is
  not a separate `READY` state.
- **New run creates a local shell.** Starting a new run resets the composer and
  creates another local shell rather than immediately creating a persisted session.
  These local shells also use `PENDING` until they are promoted to backend-backed
  runs.
- **Sessions currently render under Today.** The current implementation builds one
  `TODAY` session group for local and persisted sessions. There is no `DEFAULT`
  group in the sidebar contract; Default Session remains the first item within
  `TODAY`.
- **First prompt promotes only when shared persistence is available.** When the
  authenticated shared session list succeeds, the first prompt from a local shell
  promotes that shell through the shared workspace run creation path. Shared run
  creation receives only `sourceFlowId`, `sessionId`, and `title`; it must not
  receive the prompt text, files, evidence scope, or agent name. The backend run
  id is bound to the existing local shell; the stable sidebar `sessionId` is
  preserved. The shell's `runId` is optional and absent until first prompt
  promotion succeeds; promotion changes `isLocalShell` from `true` to `false`
  and attaches the returned `runId` and status for subsequent session
  operations.
- **Evidence Scope uses backend UUID authority.** The composer loads options from
  `GET /api/v1/workspace/evidence-scopes` and treats each option's UUID `id` as
  the only selected value that may become `evidenceScopeId`. The composer starts
  empty when there is no selectable UUID-backed scope and never defaults to a
  textual scope such as `finance_curated`. Test and development fixtures should
  seed at least one UUID-backed option for happy paths. Scope rows without a
  UUID `id` stay visible but disabled with a `disabledReason` as
  unavailable/context-only options so users cannot select a textual scope that
  would be dropped from the payload. First prompt shared-run creation still
  sends only `sourceFlowId`,
  `sessionId`, and `title`; the selected UUID evidence scope is sent only when
  the prompt is posted to `/messages/stream`.
- **Refresh restores the last accessible run selection.** The page stores the
  selected session id and selected run id per source flow in browser storage
  using keys such as `agent-workspace:selected-session:{sourceFlowId}` and
  `agent-workspace:selected-run:{sourceFlowId}`. After shared sessions are
  fetched and mapped on reload, it restores the last selected persisted run when
  that session/run is still present and accessible. If the stored session or run
  no longer exists, or run detail returns a not-found/unauthorized response, the
  page clears the stale run selection and falls back to Default Session.
- **Authenticated sessions persist through shared workspace APIs.** Persisted
  session lists and session details come from the shared workspace session APIs
  when the backend can resolve a real authenticated user identity. In shared
  persistence mode, the sidebar list request goes to
  `/api/v1/workspace/shared/flows/{source_flow_id}/sessions` and sends the
  current search text, status filter, page size, and page cursor as `q`,
  `status`, `limit`, and `cursor` query params. The server-returned sessions
  are the source of truth; the sidebar only falls back to local filtering when
  shared persistence is unavailable and the workspace remains ephemeral. That
  local-only fallback must still apply the same frontend search and status
  predicates instead of showing every local shell unfiltered.
- **Sidebar search and status filter reset pagination.** Any `q` or `status`
  change, or a source flow change, clears the current cursor and drops cached
  persisted pages before the next shared list request. This prevents stale
  unfiltered persisted sessions from surviving under a more specific search or
  status filter.
- **Shared sessions page explicitly.** The shared session list stores the latest
  server `nextCursor` and shows a compact Load more action instead of infinite
  scroll. Cursor pages append only new persisted session ids, keep Default
  Session first, and preserve any local New run shells during refreshes and
  while additional persisted sessions load.
- **Empty search is explicit.** When a non-empty search has no matching local or
  server-returned sessions, the list shows the empty-search state. It must not
  fall back to stale unfiltered shared-session pages or otherwise render
  sessions that do not match the active `q`/`status` predicates.
- **Sidebar session states are additive to the local shell.** The sidebar shows
  compact loading, retry, empty-search, and local-only notes inside the list
  region, but it does not use those notices as a replacement for a provided
  Default Session. This keeps the stable local reset target visible while shared
  session persistence is still loading or temporarily unavailable.
- **AgentWorkspacePage owns the sidebar search shortcut.** While this page is
  mounted, `⌘K` on macOS and `Ctrl K` elsewhere focus the RunSidebar search
  input from safe page chrome only. `RunSidebar` only renders the input,
  platform-aware hint, and forwarded `searchInputRef`; it does not register a
  global keydown listener. The page-owned shortcut intentionally does not steal
  focus from inputs, textareas, selects, or contenteditable regions so prompt
  drafting and other text editing keep their native keyboard behavior.
- **Rename is keyboard-testable.** Session rename uses the focused
  `data-testid="workspace-session-rename-input"` textbox and supports direct
  keyboard input without browser clipboard access. `Enter` saves the draft
  through the parent rename handler and `Escape` cancels the draft.
- **Public and `AUTO_LOGIN` visitors stay ephemeral.** Visitors without a real
  authenticated identity, including public fallback and `AUTO_LOGIN` fallback
  flows, remain local-only. When the shared session list is identity-gated with
  `401`/`403`, the page marks shared persistence unavailable, keeps the Default
  Session/local shells, and does not retry owner/private workspace APIs. A first
  prompt from a local shell returns without calling shared create-run, shows
  "Sign in required to persist Agent Workspace runs.", and leaves the prompt
  text retryable.
- **Delete resets and cleans up.** Deleting the Default Session resets it to a fresh
  local shell. Deleting a promoted/persisted session also archives or deletes the
  backend session state through the shared workspace backend APIs before the UI
  returns to the fresh Default Session.

- **Prompt execution has one shared entry point.** `useWorkspacePromptExecution` owns
  run promotion, stream submission, abort, and persisted-run cancellation, while
  the bottom composer owns editable prompt context. Both composer Send and
  TopBar Run call the hook-backed shared submission path. Local shells
  are promoted with the shared create-run endpoint, but
  `POST /api/v1/workspace/runs/{run_id}/messages/stream` is the only
  first-prompt persistence and execution entry point. Persisted runs send
  follow-up messages to the same run message endpoint. The composer may render a
  temporary client-only user message for immediate feedback, but the persisted
  server message from `/messages/stream` replaces that optimistic copy. The same
  user prompt is deduped by session/user/text (`sessionId`, user actor, and
  text) so refreshes or message refetches must not render both the optimistic
  prompt and the persisted server copy. Successful submissions clear prompt text plus pending file chips
  while failed submissions preserve them for retry.
- **Attachments are run-scoped after persistence.** The Attach control is enabled
  only when the selected session has a persisted `runId`. Its visible label is
  wired to the file input with `htmlFor`/`id`, and the file input uses
  `data-testid="workspace-attachment-input"` for browser tests. Local shells keep
  Attach disabled and never call `POST /api/v1/workspace/runs/{run_id}/attachments`.
  Persisted uploads send multipart `file`, optional `purpose`, and optional
  `evidence_scope_id`, render only safe metadata (`id`, safe filename, MIME type,
  byte size, created time), sanitize path-like filenames before displaying chips,
  and keep failed uploads as one retryable chip instead of duplicating entries.
- **Center conversation renders only user-safe transcript text.** `RunMainPanel`
  renders user-authored text, assistant natural-language text, and safe error
  text that is already suitable for user display. Agent Steps JSON, tool/status
  or debug payloads, trace payloads, raw build events, and non-text content
  blocks are diagnostics, not chat bubbles. If those raw events are safe to
  expose, keep them in `TraceConsoleBar` / TraceConsole or Raw Events surfaces
  only; streaming reducers may use them for invalidation and status updates but
  must not promote them into the center conversation thread.
- **Bottom trace console data is hook-owned and separate from Inspector data.**
  `useWorkspaceTraceConsoleData` owns the bottom `TraceConsoleBar` active tab,
  collapsed state, lazy timeline/raw events/guardrails/retries queries, and the
  console-specific display model. Keep its query enablement tied to persisted
  runs, expanded console state, and active console tab. Inspector trace queries
  remain owned by `useWorkspaceInspectorData` so opening, collapsing, or changing
  bottom console tabs cannot accidentally couple Inspector UI state.
- **Stop uses a two-layer cancellation model.** Composer Stop and TopBar Stop
  share the same cancellation path. The first layer aborts the active frontend
  create/message HTTP request with `AbortSignal`. If no request is in flight, the
  second layer checks whether the selected persisted run is `PENDING`, `RUNNING`,
  or `BLOCKED` and calls `POST /workspace/runs/{runId}/cancel` for a persisted
  soft cancel. Soft cancel stores the run as `FAILED` with cancellation metadata
  because the current workspace status enum has no `CANCELLED` status. The cancel
  mutation refreshes selected run detail plus the shared session list and
  invalidates run-scoped message, trace, guardrail, and ops caches so persisted
  state remains authoritative even if the SSE event arrives late.

## Inspector contract

- Active Inspector tabs, including Overview, render only API-backed normalized data, loading, error, explicit empty state, or local-shell/no-run copy. They must not render fixed demo data or local diagnostic constants as active tab content. Lazy inspector retries are page-owned refetch handlers passed down through section state; child components must not start their own run-scoped queries.
- Trace data comes from `/workspace/runs/{run_id}/trace/summary` and `/workspace/runs/{run_id}/trace`. Trace rendering priority is `summary.timeline` first, then `detail.rawEvents` as fallback, then the empty state.
- The Trace tab has two views and opens on **Summary**. Summary renders the plain-language activity feed built by `src/features/agent-workspace/normalizers/normalizeTraceActivity.ts`: raw event names (`trace.event.created`, `vertex_output_not_chat_visible`) are mapped to user-recognisable phases, consecutive same-phase events collapse into one counted step, and each step expands to reveal its underlying raw rows. **Technical** renders the unchanged raw surface (stage timeline, handoff verification, retry groups, audit replay). The toggle is local component state; `defaultView` exists so tests can mount the technical surface directly and is not wired through `RunInspectorPanel`.
- The activity feed is presentation-only. It derives entirely from the already-normalized `summary.timeline`, adds no queries, and must not become a second source of trace truth. Event classification keys off `eventType`/`actor`/`level`/`status`, which `mapWorkspaceTraceSummaryTimelineItem` preserves on `TraceTimelineItem`; unmapped event types fall back to a humanized label rather than being dropped.
- A trace timeline covers the whole **session**, which can hold several prompts, so the activity feed segments it into turns: a `received` phase following a terminal phase (`answer`/`done`/`failed`) starts a new turn. Two timing rules depend on this and both have regression tests:
  - A step's duration extends to the start of the next phase **within the same turn** only. Without the turn boundary, the last step of a turn absorbs the user's idle time before the next prompt — a `Finished` step reported `17m 8s` for what was a 100ms event.
  - The header duration is time **worked**: the sum of each turn's own span, not last-event-minus-first-event (which for a multi-turn session is mostly idle and read as a 48-minute run) and not the sum of step durations (merged setup phases overlap, so that double-counts). For a single-turn run the two definitions coincide.
- `message.created` maps by actor: `assistant` is the answer, `tool` is work, and `user`/absent is a received prompt. An absent actor must not default to the answer — that both mislabels the step and removes the turn boundary the timing rules depend on.
- Missing Trace handoff data and missing or empty `retryGroups` render their empty states.
- Overview must not render fixed demo cards such as Snowflake unless those cards are returned by the API and present in normalized Overview data.
- Local-shell non-Overview tabs do not issue run-scoped API calls; they render local-shell/no-run copy until a persisted `runId` exists.
- `computeInspectorTabDots` is the single source for Inspector warning dots. It uses normalized section data plus endpoint/action errors for Guardrails, Evidence, Trace, Memory, and Ops, and suppresses dots for no selected session or local-shell sessions.
- Conversation message timestamps render in browser-local `YYYY-MM-DD HH:mm:ss`; invalid or structurally impossible timestamp strings remain unchanged.

## TopBar action contract

The TopBar owns the always-visible Run, Stop, Refresh, Scope Lock, Approvals,
and Notifications action surfaces, but only calls frontend-owned handlers; it
does not introduce standalone backend APIs. Actions are enabled only when the
selected workspace item has the run state needed by that action.

- **Refresh** requires a selected run id. It currently refreshes the lightweight
  TopBar summary, messages, and only the data for the currently active inspector
  tab (`trace`, `guardrails`, `evidence`, `memory`, or `ops`). It does not
  necessarily refetch full run detail unless the full-detail query is explicitly
  wired into this refresh path. The button exposes busy state while those selected
  queries are already loading or fetching.
- **Scope Lock** requires a persisted selected run. It patches the selected run
  with the current title and pinned state plus the toggled `display.scopeLocked`
  value, reusing the shared optimistic update and rollback path. Local shell runs
  keep this action disabled because there is no backend run to patch.
- **Approvals** displays the pending count derived from run approval fields,
  approval request status, or backend display text. Until a dedicated approvals
  tab or drawer exists, clicking the action switches to Guardrails as the closest
  existing review surface.
- **Notifications** displays the attention count from TopBar summary/display data
  (`notificationSummary.attentionCount` or `display.notificationAttentionCount`).
  The UI intentionally says "attention items" rather than "unread" because
  there is no per-user read-state model. A standalone notifications summary API is
  optional and only needed for a dedicated bell list or drawer. Until a dedicated
  notifications/events panel exists, clicking the action switches to Trace.

## Final regression pass — 2026-06-10

This README was updated during the final regression pass only; no new Agent Workspace UI capability was introduced.

### Covered regression items

1. First user message deduplication is owned by the page-level prompt path and message reconciliation: optimistic first prompts are replaced by persisted `/messages/stream` messages rather than rendered twice.
2. Streaming diagnostic JSON is excluded from the center transcript; only renderable text/markdown/plaintext blocks are displayed as conversation body text.
3. `RunMainPanel` does not render Overview / Guardrails / Evidence / Trace / Memory / Ops tabs; those tabs remain Inspector-owned.
4. Local shells do not enable run-scoped detail/message/trace/guardrails/evidence/memory/ops queries and cannot upload attachments before a `runId` exists.
5. First prompt promotion order is create shared run without `initialMessage`, bind returned `runId`, then stream the prompt once.
6. Persisted runs/messages are refetched through workspace queries and restored after refresh.
7. Inspector sections consume API-backed normalized data or explicit loading/error/empty/local-shell states; active content must not use mock fixtures.
8. TraceConsole tab, collapse, and height state are independent from Inspector state.
9. Export JSON/Markdown uses the run export endpoint; redaction is backend-owned and must be verified in exported memory/evidence/trace payloads.
10. Attachments are uploaded only for persisted runs; filenames and error messages are sanitized before display.
11. Evidence scope selection sends only a backend-returned UUID `id` in prompt and attachment payloads; no-UUID options are disabled and first-prompt create-run payloads omit evidence scope context.
12. Scope Lock is disabled without a persisted run and handles mutation rollback/error state on persisted runs.
13. Sidebar search/filter is wired to shared-session query params and local fallback filtering.
14. 1024×768 layout remains supported by the flex/resizable shell.
15. Conversation timestamps render browser-local `YYYY-MM-DD HH:mm:ss`.
16. Markdown-like text, including `javascript:` URLs, is rendered as text and not executed.
17. Random workspace URLs use the generic unavailable fallback.
18. The automated unit regression run did not surface unhandled AgentWorkspacePage AxiosError or blocking JavaScript errors; manual browser validation should still confirm the console stays clean.

### Commands run

- `cd src/frontend && npm run test -- src/pages/AgentWorkspacePage` ✅ passed: 28 suites, 635 tests.
- `cd src/frontend && npm run test -- src/controllers/API/queries/workspace` ✅ passed: 4 suites, 59 tests.
- `cd src/frontend && npm run lint` ⚠️ failed with existing unrelated repository-wide Biome diagnostics outside AgentWorkspacePage.
- `cd src/frontend && npm run type-check` ⚠️ failed with existing unrelated repository-wide TypeScript diagnostics outside AgentWorkspacePage.
- `cd src/frontend && npm run build` ✅ passed with existing build warnings.
- `cd src/backend/base && pytest langflow/tests/services/workspace -q` ❌ failed before collection in ambient Python because backend dependencies were unavailable.
- `cd src/backend/base && pytest langflow/tests/api/v1/test_workspace.py -q` ❌ failed before collection in ambient Python because the backend package was unavailable.
- `cd src/backend/base && uv run pytest ...` ⚠️ was attempted for both backend targets but could not complete because PyPI dependency fetches were blocked by tunnel/connect failures.

## Inspector data orchestration

Right-side `RunInspectorPanel` data orchestration is owned by `src/features/agent-workspace/hooks/useWorkspaceInspectorData.ts`. The hook keeps the inspector active tab, inspector run-scoped query enablement, normalized section data, retry handlers, action state, and tab-dot derivation together while preserving lazy fetches by active tab. Bottom `TraceConsoleBar` state and TraceConsole query enablement remain separate in `src/features/agent-workspace/hooks/useWorkspaceTraceConsoleData.ts` so console tab/collapse behavior does not change inspector query behavior.

## Context reference cleanup — 2026-06-16

After the Agent Workspace hook/container extractions, reference cleanup is intentionally compiler- and ripgrep-driven:

- Keep `AgentWorkspacePage/index.tsx` as the stable route module that delegates to `AgentWorkspacePageContainer`.
- Keep shared workspace APIs, local-shell session mappers, inspector data hooks, and trace-console hooks because they are still referenced across the route, component tests, API hook tests, and Playwright shared-session coverage.
- Remove only UI modules with no production consumers after whole-frontend reference checks. The obsolete main diagnostic panel experiment, standalone `WorkspaceTabs`, older `UncertaintyCard`, and unused legacy `ApprovalCard` were removed; current behavior keeps conversation surfaces in `RunMainPanel`, diagnostic surfaces in `TraceConsoleBar`, approval actions in the current inspector sections, and uncertainty details in `UncertaintySection` through `RunInspectorPanel`.
- Do not remove backend workspace API hooks from frontend cleanup unless ripgrep and compiler evidence prove they are unused outside Agent Workspace, shared API hook tests, Flow Builder, Playground, RBAC, and Microsoft connector paths.

## Hook Boundary Test Matrix

The Agent Workspace hook-boundary regression matrix is covered by colocated Jest tests:

- `src/features/agent-workspace/hooks/useAgentWorkspaceInitialization.test.ts` covers public-flow initialization, invalid workspace boundaries, loading state, and API failures.
- `src/features/agent-workspace/hooks/useWorkspaceSessions.test.tsx` covers default/local sessions, shared sessions, selection persistence, rename success/rollback, delete fallback, pagination, and local-only mode.
- `src/features/agent-workspace/hooks/useWorkspaceRunSelection.test.ts` covers no selection, local shells, persisted runs, and run-scoped query enablement.
- `src/features/agent-workspace/hooks/__tests__/useWorkspacePromptExecution.test.ts` covers direct streaming, local-shell promotion, create/stream failures, stream event forwarding, abort, cancel, and payload forwarding.
- `src/features/agent-workspace/hooks/useWorkspaceInspectorData.test.ts` and `useWorkspaceTraceConsoleData.test.ts` cover lazy inspector/trace queries, local-shell query suppression, tab-dot compatibility, and independent inspector/console trace state.
- `src/pages/AgentWorkspacePage/__tests__/index.test.tsx` remains the integration safety net for route layout, New Run promotion, shared TopBar/composer execution paths, Stop semantics, and local-only persistence messaging.
- `src/pages/AgentWorkspacePage/__tests__/production-static-mock-dependencies.test.ts` includes static route/import regressions for Agent Workspace, RBAC groups, Microsoft Graph Connection, Flow Builder, and Playground imports.


## Conversation-first cleanup

The main panel now consumes the feature-owned `WorkspaceConversationThread` adapter and the shared `features/conversation` timeline primitives. The old page-local `ConversationThread` renderer and page-local `WorkspacePromptInput` implementation were removed; tests import the feature-owned modules directly. The page may import feature modules, but `src/features/*` must not import `pages/AgentWorkspacePage`. Runtime prompt files continue to use `filePath`/`uri` values only; `attachmentId` remains audit/display metadata.

## Step 12 validation note

The page continues to own route and layout orchestration only. Conversation normalization, timestamp display formatting, message articles, empty/loading/error states, and sender display-name behavior are handled by `src/features/conversation`, and the Agent Workspace-specific adapter remains `src/features/agent-workspace/components/WorkspaceConversationThread`. The old page-local conversation renderer and smart composer implementation remain removed. Final validation found the shared conversation tests and production build passing, while the broader page integration suite still has stream/cache assertions to address before declaring the full Step 12 checklist complete.

## Conversation sync hardening coverage — 2026-06-17

Review hardening tests now cover canonical `virtualFlowId` identity, Default Session display-title semantics, anonymous ClientConversationStore Workspace/Playground synchronization, runtime `filePath`/`uri` file submission boundaries, markdown/control-payload filtering, sender display-name fallbacks, stream reducer cache alignment, and static feature/page import boundaries. The Workspace page remains responsible for layout and run overlay composition only; shared conversation state lives in `src/features/conversation`, and Agent Workspace-specific adapters live in `src/features/agent-workspace`.

## Review follow-up hardening — 2026-06-17

The related Agent Workspace focused tests now pass after aligning anonymous no-run prompts with `ClientConversationStore` virtual-flow/session ids and fixing the `uuid.v5.DNS` mock shape. Additional reducer and markdown tests cover message upsert/removal, safe workspace error text, JSON fenced code, `status`/`data` markdown tables, and normal prose that mentions control/debug terms. The large page integration suite still has existing stream invalidation/message visibility and React `act(...)` failures documented in the conversation sync plan.

## 2026-06-17 hardening status

- Conversation-first Main Panel behavior is the intended source of truth; WorkspaceRun messages are overlay/cache compatibility only.
- The page integration suite was re-run and still has 19 failures around stream invalidation/message visibility and React `act(...)` warnings. These are documented as remaining validation blockers, not product-feature work.
- Focused stream reducer, agent-workspace, conversation storage, ConversationTimeline, architecture tests, and scoped Biome for changed production/test files were run locally.

## Conversation sync fix pass — 2026-06-17

This branch is `codex/workspace-conversation-sync-ui-dev`, created from local ui-dev-equivalent head `152a8236`. The page remains conversation-first: stream-created/completed/delta messages update `useConversationMessages` cache entries by exact `[sourceFlowId, sessionId]`, while run detail/topbar/messages/event queries remain overlay caches. If a remove event omits a session id, the page invalidates the source-flow conversation prefix instead of mutating every session cache.

The pass did not edit the Playground upload-button files and the focused upload-button test passes, preserving the recent disabled tooltip/title/aria-label and click-guard behavior. Trace enum persistence files were not touched. Added/fixed tests cover ClientConversationStore revision snapshots, authenticated `session_id` query scoping, and anonymous no-run unavailable-message behavior. Remaining risk: the large AgentWorkspacePage integration suite still needs a reliable green run in CI/local after prior stream-cache harness instability.

## Conversation sync blocker follow-up — 2026-06-17

The page integration test harness now models production session filtering for `useConversationMessages` and preserves messages when React Query updaters return `undefined`. The page suite passes locally with 221 tests. Client conversation snapshots are read through side-effect-free peeks, and same-tab local-store writes notify React subscribers through in-process listeners while keeping BroadcastChannel/storage support for cross-tab updates. Anonymous no-run submissions continue to show the completed unavailable assistant message (`streaming=false`, `error=true`) as a temporary limitation.

## Conversation sync behavior update — 2026-06-17

- **Session rename stability.** Session rename is display-title-only. The visible title changes, but the stable session id remains the routing/query/cache key for sidebar selection, conversation messages, run overlays, and Playground compatibility. Renaming must not rewrite `MessageTable.session_id`, `WorkspaceRun.session_id`, or frontend conversation query keys.
- **Composer clears on stream start.** Successful submission now clears prompt text and pending file chips when the stream starts, not after the full stream completes. This makes the composer immediately ready for the next prompt while the conversation timeline and run overlay continue reconciling streamed/persisted messages. Failed submissions before stream start keep the draft text and pending chips retryable.
- **Remaining risks.** Invalid route behavior is still unresolved pending product confirmation; local unbound session persistence remains limited to client storage and may be cleared by TTL/browser storage eviction; anonymous public-build execution still uses the temporary unavailable assistant message because no anonymous public-build adapter has been added.
