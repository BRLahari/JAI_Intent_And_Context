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
