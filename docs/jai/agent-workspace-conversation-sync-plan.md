# Agent Workspace conversation sync plan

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

- `ConversationThread`: needed/transitional. Page-local rendering remains in place until the shared presentational components are introduced in a later step.
- `RunMainPanel`: needed/transitional. It remains the page layout component and will be reduced after the conversation adapter exists.
- `WorkspacePromptInput`: needed/transitional. It remains workspace-specific because evidence-scope discovery and attachment uploads are not shared conversation concerns.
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
