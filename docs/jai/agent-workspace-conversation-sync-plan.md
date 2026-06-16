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
