# Agent Workspace Conversation Sync Plan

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
