# Agent Workspace Conversation Sync Plan

## Step 1 status: shared conversation contracts and normalizers

The conversation sync work now has an independent feature module at `src/frontend/src/features/conversation`. This module is intentionally page-agnostic and must not import `@/pages/AgentWorkspacePage`.

### Added contracts

- `ConversationRole` supports `user`, `assistant`, `tool`, `system`, and `unknown` roles.
- `ConversationFile` treats `filePath`/`uri` as runtime file inputs and keeps `attachmentId` as optional audit/display metadata only.
- `ConversationMessage` normalizes legacy message records into a shared transcript shape for Workspace and future Playground usage.
- `ConversationSessionItem` captures shared session list state without depending on Agent Workspace page internals.

### Added normalizers

- `normalizeConversationMessage` accepts legacy MessageTable-style snake_case and camelCase records, preserves properties/session metadata/content blocks, normalizes roles, and keeps streaming empty assistant messages renderable.
- `normalizeConversationFiles` maps string paths and object `path`/`filePath`/`uri` fields to runtime files, while rejecting attachment-id-only objects so audit metadata is never promoted into `files[]`.
- `resolveConversationDisplayName` resolves user, assistant, tool, and fallback labels while replacing generic assistant names with the selected run agent name.

### Reference classification from required search

- `ConversationThread`: dead old architecture removed. The active renderer is feature-owned `WorkspaceConversationThread`, composed from shared conversation primitives.
- `RunMainPanel`: needed/transitional. It remains the page layout component and will be reduced after the conversation adapter exists.
- `WorkspacePromptInput`: needed and feature-owned under `features/agent-workspace/components`; it remains workspace-specific because evidence-scope discovery and attachment uploads are not shared conversation concerns.
- `useGetWorkspaceRunMessages`: needed. Existing workspace query hooks remain the run-message API source until the shared conversation source of truth is wired.
- `useWorkspaceRunSelection`: needed. Current selection logic continues to own persisted run/session query composition.
- `default-session`: needed. Existing default session behavior remains unchanged for this extraction-only step.
- `attachmentId`: needed. The new file normalizer documents and tests the runtime boundary: `attachmentId` alone is not a file path.
- `WorkspaceRunAttachment`: needed. Backend/frontend attachment API contracts remain unchanged.
- `@/pages/AgentWorkspacePage` under `src/frontend/src/features`: boundary check. Existing feature code continues to avoid page imports, and the new conversation feature has no page dependency.

## Anonymous / AUTO_LOGIN client sync store

Step 3 adds a client-only conversation persistence layer for unauthenticated and AUTO_LOGIN users. Authenticated users continue to use DB-backed Workspace messages; the client store never writes to server APIs.

### Store files

- `src/frontend/src/features/conversation/storage/clientConversationStore.ts`
- `src/frontend/src/features/conversation/storage/useClientConversationStore.ts`
- `src/frontend/src/features/conversation/storage/clientConversationStore.test.ts`

### Behavior

- Records are keyed by `virtualFlowId`, where anonymous/AUTO_LOGIN callers derive that id from `uuid5(clientId + sourceFlowId)`.
- The default session's actual id is the `virtualFlowId`.
- The default session's display title is `Default Session`.
- Rename mutates display-title metadata only and does not rewrite message `sessionId` values.
- Delete removes the selected session's message bucket and title metadata.
- Messages are stored in `localStorage` with an anonymous-record TTL.
- `BroadcastChannel` is used for same-origin tab sync when available.
- The browser `storage` event remains a fallback subscription path.
- Legacy `sessionStorage[virtualFlowId]` values are migrated when they are compatible with the simple Playground message-array shape.

### API

The store exposes:

- `getSessions(virtualFlowId)`
- `getMessages(virtualFlowId, sessionId)`
- `setMessages(virtualFlowId, messages)`
- `appendOrUpdateMessage(virtualFlowId, message)`
- `removeMessage(virtualFlowId, messageId)`
- `setSessionTitle(virtualFlowId, sessionId, title)`
- `deleteSession(virtualFlowId, sessionId)`
- `getSelectedSession(sourceFlowId)`
- `setSelectedSession(sourceFlowId, sessionId)`
- `subscribe(virtualFlowId, callback)`

### Dependency boundary

The implementation lives under `features/conversation` and imports only shared conversation contracts. It does not import `pages/AgentWorkspacePage` internals, preserving the feature boundary guarded by static architecture tests.

## Step 5 upload contract completion — 2026-06-16

The workspace upload contract now returns runtime-readable `uri`/`filePath` values. Composer file chips normalize upload success into `{ attachmentId, filePath, name, mimeType, sizeBytes }` semantics and submit runtime `files[]` from `filePath`, while keeping the attachment id out of runtime payloads and display filenames.

Run-scoped uploads still write attachment audit rows. A shared source-flow upload route is available for authenticated shared workspaces before a run exists: `POST /api/v1/workspace/shared/flows/{source_flow_id}/attachments`.

## Step 6 backend/API status

The backend keeps the compatibility `/api/v1/workspace` shared session and run endpoints instead of adding a separate `/api/v1/conversations` router. This is the least-invasive route because existing Agent Workspace hooks already consume the workspace route family.

Implemented contracts:

- Shared/public default sessions use the server-derived virtual flow id as the stable actual session id: `compute_virtual_flow_id(current_user.id, sourceFlowId)`.
- The default shared session display title remains `Default Session` unless display metadata is renamed.
- Session rename semantics are display-only. Renaming updates run/message display metadata and preserves both `MessageTable.session_id` and `WorkspaceRun.session_id`.
- Session list items use the structured conversation shape: `id`, `title`, `hasMessages`, `runId`, `status`, `agentName`, `updatedAt`, `timeLabel`, and `isDefault`.
- When more than one `WorkspaceRun` shares a session id, the list overlay chooses the latest run by `updatedAt || createdAt`, with id as a deterministic tie-breaker.
- Workspace run message responses include sanitized `properties` alongside content blocks and session metadata.
- AUTO_LOGIN callers without an explicit bearer token, auth cookie, or API key remain blocked from shared persistence. Anonymous/client-id-only continuity stays local and must not create shared rows.

No migration is required for this step because display titles are stored in existing `WorkspaceRun.metadata_json.display_title` and `MessageTable.session_metadata.display_title` compatibility fields.

## Step 2 status: shared ConversationTimeline renderer

The shared conversation feature now includes page-agnostic timeline presentation components under `src/frontend/src/features/conversation/components`:

- `ConversationTimeline.tsx` renders normalized `ConversationMessage[]`, owns loading/error/empty states, preserves the `conversation-centered-column` and `workspace-message` test IDs, and accepts minimal `theme`/className props for Agent Workspace-compatible styling without importing page internals.
- `ConversationMessage.tsx` renders each message article with role-aware avatar labels, safe text/table bodies, compatible content-block labels, streaming placeholders, and file chips.
- `ConversationMessageHeader.tsx` resolves user/assistant display names and shows category/error/streaming badges, normalized timestamp text, AM/PM marker, and shared `MessageMetadata` for `properties.usage` plus `properties.build_duration`/`duration`.
- `ConversationFileList.tsx` renders file chips using `file.name`, which is already normalized from the original display filename or `basename(file.filePath)`. `attachmentId` remains audit/display metadata and is never displayed as a fallback filename.
- `ConversationEmptyState.tsx` provides reusable empty/loading/error states with the existing workspace loading/error test IDs.

The renderer is now wired into `RunMainPanel` through `features/agent-workspace/components/WorkspaceConversationThread`. The page-local `ConversationThread` duplicate was removed.

### Step 2 reference classification

- `ConversationThread`: removed. `WorkspaceConversationThread` is the Agent Workspace adapter over `ConversationTimeline`.
- `RunMainPanel`: still needed. It now composes feature-owned conversation and prompt components while retaining page-level layout, header, fallback, and trace-console wiring.
- `WorkspacePromptInput`: moved to `features/agent-workspace/components` because workspace uploads/evidence scopes are outside the shared conversation renderer boundary.
- `useGetWorkspaceRunMessages`: needed. Existing workspace message queries remain the data source for persisted runs.
- `useWorkspaceRunSelection`: needed. Run/session selection remains in the Agent Workspace feature hooks.
- `default-session`: needed. Default session id/display semantics are unchanged.
- `attachmentId`: needed. New renderer tests verify attachment ids are not displayed as filenames.
- `WorkspaceRunAttachment`: needed. Attachment API contracts remain unchanged.
- `@/pages/AgentWorkspacePage` under `src/frontend/src/features`: boundary check. The new conversation components do not import page internals.

## Step 10 status: stable session id and display-title rename/delete semantics

Session rename/delete compatibility now uses the same stable-id contract across Agent Workspace, shared conversation state, and Shareable Playground compatibility paths:

- The default session actual id is the virtual flow id for shared/authenticated and anonymous/AUTO_LOGIN conversation surfaces; its display title is `Default Session`.
- Rename updates display-title metadata only. It must not rewrite `MessageTable.session_id`, `WorkspaceRun.session_id`, client-store `message.sessionId`, or Playground message `session_id`.
- Existing old renamed sessions keep their current session id as the stable id. If no display title metadata exists, the client fallback title is the session id itself.
- Delete clears visible message/title state for the requested stable session id. Backend workspace delete archives linked `WorkspaceRun` rows and deletes user-owned messages; client delete removes the local message bucket and title metadata. Deleting/clearing the default session leaves the synthetic default row available.
- Playground compatibility rename calls now pass display-title query metadata to backend monitor routes and keep React Query message caches under the original stable session id.


## Step 11 cleanup status

Reference classification after the cleanup:

- `WorkspaceConversationThread`: still needed; feature-owned Agent Workspace adapter over shared conversation primitives.
- `WorkspacePromptInput`: still needed; feature-owned smart composer for workspace evidence scopes and attachment uploads.
- `useGetWorkspaceRunMessages` and `/workspace/runs/{runId}/messages`: still needed for persisted run fallback/export/debug/tests.
- `default-session`: still needed as compatibility test/service coverage, while virtual-flow default session semantics are documented separately.
- `WorkspaceRunMessageRead`: still needed at API boundaries and stream reducers; not used as a page-local renderer contract.
- `attachmentId`: still needed as audit/display metadata only; runtime `files[]` uses `filePath`/`uri`.
- `@/pages/AgentWorkspacePage` imports from `src/features/*`: dead/forbidden; static architecture tests guard against them.

The page-level duplicate conversation renderer and page-local smart composer implementation were removed after imports moved to feature-owned modules.

## Step 12 validation status

Final validation was run after the conversation sync extraction. The shared conversation feature tests pass after keeping normalized message timestamps as source values and formatting timestamps only at render time. The validation also confirms the shared header uses generic sender fallback rules so workspace user labels display as the current user while meaningful user names remain available for other surfaces.

Reference classification from the required `rg` pass remains:

- `ConversationThread`: needed only as the feature-owned `WorkspaceConversationThread`/shared timeline replacement and in tests/docs; the old page-local implementation is removed.
- `RunMainPanel`: still needed as page-level layout composition for header, conversation adapter, prompt input, and trace console.
- `WorkspacePromptInput`: still needed as an Agent Workspace-specific smart composer because it owns evidence scopes and workspace attachment upload behavior.
- `useGetWorkspaceRunMessages`: still needed at the workspace run-selection boundary and API tests; it is not imported by `RunMainPanel` as the primary timeline source.
- `useWorkspaceRunSelection`: still needed for session/run overlay selection and persisted-run query enablement.
- `default-session`: still present in backend/frontend compatibility tests and constants; new default-session semantics are virtual-flow-id based for real shared conversation state.
- `attachmentId`: still present as display/audit metadata only; runtime prompt `files[]` continues to use `filePath`/`uri` values.
- `WorkspaceRunAttachment`: still needed at attachment API/query boundaries.
- `@/pages/AgentWorkspacePage` under `src/features/*`: production feature imports pass when test files are excluded; `features/conversation/hooks/conversationArchitecture.test.ts` intentionally contains the string to enforce the boundary.

Validation results on this pass:

- `npm run test -- src/features/conversation --runInBand` passed.
- `npm run test -- src/pages/AgentWorkspacePage/__tests__/conversation-components.test.tsx --runInBand` passed.
- `npm run build` passed with existing Vite chunk-size warnings.
- `npm run type-check` failed on pre-existing broad frontend type errors outside this extraction area.
- `npm run lint` failed on existing repository-wide Biome diagnostics outside this extraction area.
- `npm run test -- src/pages/AgentWorkspacePage/__tests__/index.test.tsx --runInBand` still fails 19 tests around stream invalidation/message visibility and React `act(...)` warnings.
- `npm run test -- --runInBand` still fails existing suites including Agent Workspace index tests, uuid mock shape in `useWorkspaceSessions`, hoisted mock initialization failures, missing QueryClient provider coverage, and an undefined playground upload tooltip constant.

Backend tests were not run in this pass because no backend/API files were changed.

## Review hardening test plan — 2026-06-17

Required search pass classification before adding hardening tests:

- `useConversationIdentity|virtualFlowId|default-session`: `useConversationIdentity` derives `virtualFlowId` with uuid v5 from the authenticated user id or anonymous client id plus canonical source flow id, and exposes the default session id as that virtual id. `default-session` remains present only in local-shell/legacy compatibility tests and backend normalization paths; shared persisted defaults normalize to the virtual flow id.
- `ClientConversationStore|sessionStorage|localStorage|BroadcastChannel`: anonymous/AUTO_LOGIN sync is isolated in `features/conversation/storage`, persists per-virtual-flow records in `localStorage`, migrates compatible legacy `sessionStorage[virtualFlowId]` arrays, and notifies via `BroadcastChannel` plus `storage` event fallback.
- `display_title|displayTitle|renameSession|new_session_id|newSessionId`: rename paths now use display-title metadata. Frontend session-title hooks prefer `displayTitle` while keeping selected/query session ids stable; backend shared rename writes `display_title` metadata and preserves `MessageTable.session_id` and `WorkspaceRun.session_id`.
- `attachmentId|filePath|uri|files:`: conversation file normalization treats `filePath`/`uri` as runtime input paths and keeps `attachmentId` as audit/display metadata only. Workspace upload tests cover composer/top-bar file path mapping, while static tests guard against attachment ids being promoted into runtime `files[]`.
- `@/pages/AgentWorkspacePage` under `src/frontend/src/features`: production feature code has no page imports. The only intentional matches are static architecture tests that contain the forbidden string to enforce the boundary.
- `useGetWorkspaceRunMessages|/workspace/runs/.*/messages`: run-message query hooks and endpoints remain for run-scoped fallback/export/debug and inspector overlay behavior. `RunMainPanel` uses conversation-scoped messages as the primary timeline source instead of importing run-message queries directly.

Additional hardening tests added in this pass:

- `useConversationIdentity.test.ts` now verifies canonical source-flow identity does not inherit a stale route id when callers provide the canonical source id.
- `useClientConversationStore.test.tsx` covers `useSyncExternalStore` snapshot stability and anonymous Playground/Workspace cross-surface reads and writes through `ClientConversationStore`.
- `conversationArchitecture.test.ts` now checks both conversation and agent-workspace feature boundaries, `RunMainPanel` primary timeline architecture, and runtime-file mapping boundaries.
- `normalizeConversationFiles.test.ts` now adds explicit legacy string/path/URI normalization and attachment-id-only regression coverage for runtime `files[]`.

Backend shared-session, display-title rename, shared message isolation, AUTO_LOGIN, and upload/file-path contracts already have focused coverage in `langflow/tests/services/workspace/test_service.py` and `langflow/tests/api/v1/test_workspace.py`; no backend production code changes were needed for this hardening pass.

Validation in this hardening pass:

- `npm run test -- src/features/conversation --runInBand` passed with 11 suites / 61 tests.
- `npm run test -- src/features/agent-workspace --runInBand` still fails in pre-existing suites: anonymous no-run prompt execution local-store expectations and the existing uuid mock shape issue in `useWorkspaceSessions.test.tsx` where the mocked `uuid.v5` lacks `DNS`.
- `npm run type-check` still fails repository-wide with broad pre-existing frontend type errors. After fixing this pass's `useClientConversationStore.ts` optional-property snapshot typing, remaining reported errors are outside the new hardening files.
- `npm run lint` still fails repository-wide with pre-existing Biome diagnostics in unrelated frontend files (for example `CustomNodes/GenericNode` and `tests/utils`).

No backend tests were skipped because this pass did not touch backend implementation or backend test files; backend shared-session and upload/file-path contracts are covered by existing focused workspace service/API tests.

## Review follow-up hardening pass — 2026-06-17

Fixes from the previous hardening pass:

- `src/features/agent-workspace/hooks/__tests__/useWorkspacePromptExecution.test.ts` now passes the anonymous `selectedConversationVirtualFlowId` explicitly and verifies that no-run anonymous prompts are written to `ClientConversationStore` under the expected virtual flow id plus selected session id.
- `src/features/agent-workspace/hooks/useWorkspaceSessions.test.tsx` now mocks `uuid.v5` with the real callable shape and `v5.DNS`, and updates Default Session expectations to the virtual-flow session id exposed by `useConversationIdentity`.

Additional tests added in this pass:

- `ConversationTimeline.test.tsx`: JSON fenced code blocks render; markdown tables with `status`/`data` columns render; normal assistant prose that mentions JSON/debug/trace/control words remains visible while raw tool/debug/trace payloads stay filtered by existing coverage.
- `workspaceConversationStreamReducer.test.ts`: `message.created` upserts by id, `message.removed` deletes the matching cached message, and `workspace.error` replaces raw debug/trace JSON with safe user-visible error text.
- `langflow/tests/services/workspace/test_service.py`: session run-overlay selection now covers active `RUNNING`/`BLOCKED` preference, latest `updated_at` selection when no run is active, and latest `created_at` fallback when `updated_at` is missing.

Existing backend tests covering the requested shared contracts:

- Shared default virtualFlowId/default title: `test_list_shared_sessions_uses_public_source_virtual_namespace`, `test_create_shared_run_uses_virtual_flow_id_as_default_session_id`.
- Display-title rename with stable session ids: `test_rename_shared_default_session_updates_display_title_only`, `test_rename_run_backed_session_updates_primary_run_title_and_preserves_session_id`.
- Message properties: `test_workspace_message_read_includes_properties`.
- AUTO_LOGIN shared persistence gate: `test_shared_workspace_sessions_reject_auto_login_without_real_identity`, `test_shared_workspace_sessions_allow_auto_login_with_explicit_identity`.
- Upload/runtime file path and sanitization: `test_workspace_attachment_filename_sanitization_removes_path_segments`, `test_workspace_attachment_filename_sanitization_uses_hash_fallback`, plus the workspace API upload/filePath tests in `langflow/tests/api/v1/test_workspace.py`.

Validation results for this pass:

- `npm run test -- src/features/conversation --runInBand` passed with 11 suites / 64 tests.
- `npm run test -- src/features/agent-workspace --runInBand` passed with 9 suites / 53 tests after updating the two failing related tests.
- `npm run test -- src/pages/AgentWorkspacePage/hooks/workspaceConversationStreamReducer.test.ts --runInBand` passed with 48 tests.
- `npm run test -- src/pages/AgentWorkspacePage/__tests__/index.test.tsx --runInBand` still fails 19 tests around integration stream invalidation/message visibility and React `act(...)` warnings; these failures were present before this follow-up and remain outside the focused feature/reducer fixes.
- `npx @biomejs/biome check src/features/conversation/components/__tests__/ConversationTimeline.test.tsx src/features/agent-workspace/hooks/__tests__/useWorkspacePromptExecution.test.ts src/features/agent-workspace/hooks/useWorkspaceSessions.test.tsx src/pages/AgentWorkspacePage/hooks/workspaceConversationStreamReducer.test.ts` passed for changed frontend test files.
- `npx @biomejs/biome check src/features/conversation src/features/agent-workspace src/pages/AgentWorkspacePage` still fails with existing formatting/import-order diagnostics in broader Agent Workspace files outside this pass.
- `npm run type-check` still fails repository-wide with existing frontend errors; after removing the prior `useClientConversationStore.ts` local errors, remaining diagnostics are outside the files changed in this pass.
- `npm run lint` still fails repository-wide with existing Biome lint diagnostics in unrelated frontend files such as `CustomNodes/GenericNode` and Playwright test utilities.
- `pytest langflow/tests/services/workspace/test_service.py -q` and `pytest langflow/tests/api/v1/test_workspace.py -q` both fail during collection in the ambient Python environment with `ModuleNotFoundError: No module named 'langflow'`. Retrying with `PYTHONPATH=.` reaches package imports but fails on missing `sqlmodel`. Retrying with `uv run` cannot fetch missing dependencies because the PyPI tunnel fails. These are environment/dependency failures, not introduced assertion failures.

## 2026-06-17 hardening validation update

- AgentWorkspacePage integration suite was re-run before changes. It still reports 19 failures centered on conversation-cache message visibility after stream cache writes plus React `act(...)` warnings from asynchronous submit/session updates.
- Added test-side conversation message subscription plumbing to the page integration mock so `queryClient.setQueriesData({ queryKey: ["useConversationMessages", flowId] })` can notify the mocked `useConversationMessages` subscriber. The remaining page failures are still classified as test-harness/cache visibility failures, not a planned product feature.
- Stream reducer/cache coverage present in this branch includes message.created upsert, message.removed deletion, workspace.error safe text, message.delta single-bubble append behavior, message.completed partial replacement/completion behavior, duplicate prompt suppression, and stream metadata normalization coverage.
- ClientConversationStore snapshot coverage present in this branch includes append, update, remove, streaming/delta-style update, rename, and unchanged-read no-churn behavior.
- Backend overlay selection validation remains environment-blocked and merge-risk-bearing locally: `pytest langflow/tests/services/workspace/test_service.py -q` cannot import `langflow`; `PYTHONPATH=. pytest langflow/tests/services/workspace/test_service.py -q` cannot import `sqlmodel`; `uv run pytest langflow/tests/services/workspace/test_service.py -q` cannot fetch `pre-commit` from PyPI due tunnel failure.
- Scoped Biome including changed production files passed after formatting: `npx @biomejs/biome check src/features/conversation/storage/useClientConversationStore.ts ... src/pages/AgentWorkspacePage/__tests__/index.test.tsx`.
- Remaining risk: backend runtime validation must be run in CI/prepared env; AgentWorkspacePage integration remains not green locally.

## Workspace conversation sync fix pass — 2026-06-17

- Current work is on branch `codex/workspace-conversation-sync-ui-dev`, created from the current local ui-dev-equivalent head `152a8236`.
- Preserved the recent Playground upload-button fix: the upload button production file and its test were not edited, and the focused upload-button test still passes.
- Preserved the trace enum persistence fix: no backend trace model, Alembic migration, trace test, or frontend trace query files were touched.
- ClientConversationStore records now carry a monotonic `revision`. Real message/session mutations increment it, and `useClientConversationStore` includes it in the stable snapshot without timestamp churn so same-count streaming/completion replacements notify subscribers.
- Authenticated conversation queries keep the session-specific query key and now pass `session_id` with `source_flow_id`; frontend session filtering remains as a safety guard.
- Agent Workspace stream cache writes are now session-exact for created/completed/delta events. `message.removed` mutates only an exact session cache when the event supplies a session id; otherwise it invalidates conservatively by source-flow prefix.
- Anonymous/AUTO_LOGIN no-run submit no longer leaves an indefinite empty streaming assistant bubble. Until a public-build adapter is added, it writes the user prompt plus a completed assistant error/status message explaining local public workspace execution is unavailable.
- Tests added/fixed in this pass cover ClientConversationStore revision changes for append/update/streaming-style update/remove/rename/no-op reads, authenticated `session_id` query params and A/B query keys, and anonymous no-run unavailable-message behavior.
- AgentWorkspacePage integration status: the suite was re-run locally and still fails 19 tests (202 pass) around mocked conversation message visibility and React `act(...)` warnings. Focused reducer, conversation, agent-workspace, upload-button, and scoped Biome checks passed.
- Remaining risks: page integration cross-session mock coverage still needs a reliable green local/CI run; a public-build adapter would be needed to produce live anonymous no-run responses instead of the temporary unavailable assistant message.

## Workspace conversation sync blocker follow-up — 2026-06-17

- AgentWorkspacePage integration status: `npm run test -- src/pages/AgentWorkspacePage/__tests__/index.test.tsx --runInBand` now passes with 221 tests. The fixed failures were stale conversation-first expectations/test-harness gaps: mocked `useConversationMessages` was not filtering by selected session, test-specific `setQueriesData` overrides swallowed session-exact conversation cache writes, run-message fallback expectations needed explicit conversation-cache fixtures, and stream overlay `setQueriesData` calls are still expected for run overlay reduction.
- `useClientConversationStore` snapshot reads are side-effect free. The snapshot now uses `peekSessionSnapshot`, which only reads the stored record projection and does not call legacy migration, `ensureSession`, `writeRecord`, broadcast, or timestamp updates.
- Same-tab subscription is local-listener backed. `ClientConversationStore.subscribe` registers in-process listeners per virtual flow id, `writeRecord` notifies them, and BroadcastChannel/storage remain for cross-tab updates. Broadcast messages carry an origin id so same-instance local notifications are not duplicated by the cross-tab channel.
- Anonymous/AUTO_LOGIN no-run behavior remains the temporary limitation: the client writes the user prompt and a completed assistant message with `streaming=false`/`error=true` explaining public workspace execution is unavailable locally; no public-build adapter was added in this pass.
- Preservation: upload-button production/test files and trace enum/migration/model/test/query files were not modified.
- Commands run: `npm run test -- src/features/conversation --runInBand`; `npm run test -- src/features/agent-workspace --runInBand`; `npm run test -- src/pages/AgentWorkspacePage/hooks/workspaceConversationStreamReducer.test.ts --runInBand`; `npm run test -- src/pages/AgentWorkspacePage/__tests__/index.test.tsx --runInBand`; `npm run test -- src/components/core/playgroundComponent/chat-view/chat-input/components/__tests__/upload-file-button.test.tsx --runInBand`; scoped `npx @biomejs/biome check ...`.

## Browser E2E and follow-up status — 2026-06-17

- Browser E2E defects from the conversation-first pass are fixed in the local AgentWorkspacePage integration harness: selected-session filtering now matches production `useConversationMessages` behavior, React Query cache updater mocks no longer drop messages when an updater returns `undefined`, and session-exact stream cache writes are visible to the rendered conversation timeline.
- Markdown and fenced-code rendering coverage is now part of the conversation test matrix. `ConversationTimeline.test.tsx` verifies JSON fenced code blocks, markdown tables with `status`/`data` columns, safe assistant prose that mentions debug/control terms, and filtering of raw diagnostic payloads.
- Upload/file display coverage is now part of the sync contract. The tests and docs assert uploaded attachments keep `attachmentId` as audit metadata only, submit runtime-readable `filePath`/`uri` values in `files[]`, sanitize path-like filenames before display, and keep failed uploads as retryable chips without duplicating entries.
- Postman follow-up status: no Postman collection or manual Postman run was updated in this pass. The backend workspace service/API contracts remain covered by the focused pytest targets documented above, but local backend validation is still environment-blocked until dependencies are available; Postman remains a follow-up item for backend/API smoke confirmation in a prepared environment.
