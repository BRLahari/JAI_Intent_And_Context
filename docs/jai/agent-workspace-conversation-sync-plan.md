# Agent Workspace conversation sync plan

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
