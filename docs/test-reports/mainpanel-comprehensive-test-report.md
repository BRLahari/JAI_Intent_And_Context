# MainPanel comprehensive test report

_Last updated: 2026-06-08_

## WorkspacePromptInput send disabled semantics

The Agent Workspace MainPanel composer now uses one explicit send gate for both the visible send button and the Cmd/Ctrl + Enter keyboard shortcut.

The send action is disabled when any of the following are true:

1. The prompt is empty or contains only whitespace.
2. The composer is loading run context.
3. A prompt submission is already in-flight.
4. One or more attachment uploads are in-flight.
5. The composer does not have a persisted backend run id.

### Initial local-session exception

Current Agent Workspace behavior still allows the first prompt in a local shell to create and persist the backend workspace run. `RunMainPanel` opts into that creation path explicitly for the empty local-session composer only. Standalone `WorkspacePromptInput` usage and selected-run composer usage keep the persisted-run-id gate enforced by default.

The first prompt promotion now separates run creation from prompt execution: create-run receives the local `sessionId`, session `title`, and abort `signal` only, then the prompt is sent once to `POST /api/v1/workspace/runs/{run_id}/messages/stream` after the backend returns a `runId`. Tests assert the create-run payload does not include `initialMessage`, `files`, `evidenceScopeId`, or `agentName`, which avoids duplicate user-message persistence and keeps the streaming endpoint responsible for user-message persistence, token deltas, and assistant completion.

## Test coverage added or updated

### `conversation-components.test.tsx`

- Verifies empty and whitespace-only prompts disable send.
- Verifies disabled click and Cmd/Ctrl + Enter do not call `onSubmitPrompt`.
- Verifies loading, submit in-flight, and missing persisted run id states block submission.
- Verifies attachment upload in-flight blocks both send paths until upload settlement.
- Keeps structured payload coverage for files, selected evidence scope, and selected agent.

### `RunMainPanel.test.tsx`

- Verifies the local empty-session composer still supports initial run creation prompts.
- Verifies selected-run loading state is propagated to the composer disabled gate.
- Verifies submit in-flight state is propagated to the composer disabled gate.
- Keeps persisted-run prompt forwarding coverage.

### `index.test.tsx`

- Verifies create-run pending state disables local initial prompt submission.
- Verifies message pending state disables persisted follow-up submission.
- Keeps existing local promotion, persisted follow-up, stream, conversation-first layout, and run action coverage passing against the new composer gate.

### `workspaceConversationStreamReducer.test.ts`

- Verifies duplicate user build messages are filtered.
- Verifies non-text and JSON-looking token chunks are ignored.
- Verifies completed assistant messages replace partial streaming bubbles.

## Center conversation and streaming regression coverage

The latest MainPanel regression coverage reflects the conversation-first center layout:

- Persisted runs do not render center MainPanel tabs for Overview, Guardrails, Evidence, Trace, Memory, or Ops.
- The conversation thread remains rendered even when the active workspace tab is changed for supporting surfaces.
- Duplicate user build messages are filtered by normalized role, session, and text so one prompt does not appear twice.
- Non-text token chunks are ignored, preventing structured token payloads from flashing as JSON in the transcript.
- A completed persisted assistant message replaces the client-only partial streaming bubble instead of appending a duplicate reply.
- Message timestamps render in local `YYYY-MM-DD HH:mm:ss` format, with invalid timestamp strings left unchanged.

## Verification command

```bash
npm test -- --runTestsByPath src/pages/AgentWorkspacePage/__tests__/conversation-components.test.tsx src/pages/AgentWorkspacePage/components/RunMainPanel.test.tsx src/pages/AgentWorkspacePage/__tests__/index.test.tsx src/pages/AgentWorkspacePage/hooks/workspaceConversationStreamReducer.test.ts --runInBand
```

## Workspace Conversation Streaming review verification (2026-06-08)

The post-implementation review re-ran the Agent Workspace conversation-streaming focused suites and the workspace backend suites. The review also updated the shared-route API tests so they explicitly mock and assert the server-side `source_flow_id -> virtual_flow_id` resolution before route handlers delegate to shared session services. That keeps route-level tests aligned with the shared/public workspace contract without bypassing the production verifier.

### Commands run

- `cd src/frontend && npm test -- --runTestsByPath src/pages/AgentWorkspacePage/__tests__/index.test.tsx src/pages/AgentWorkspacePage/components/RunMainPanel.test.tsx src/pages/AgentWorkspacePage/__tests__/conversation-components.test.tsx src/pages/AgentWorkspacePage/components/main-panels/MainPanels.test.tsx src/pages/AgentWorkspacePage/hooks/workspaceRunEventsReducer.test.ts src/pages/AgentWorkspacePage/hooks/workspaceConversationStreamReducer.test.ts --runInBand` — passed (6 suites, 238 tests).
- `cd src/frontend && npm run lint -- src/pages/AgentWorkspacePage/index.tsx src/pages/AgentWorkspacePage/components/ConversationThread.tsx src/pages/AgentWorkspacePage/components/WorkspacePromptInput.tsx src/pages/AgentWorkspacePage/hooks/useWorkspacePromptComposer.ts src/pages/AgentWorkspacePage/hooks/workspaceConversationStreamReducer.ts src/controllers/API/queries/workspace/use-post-run-message-stream.ts` — passed.
- `cd src/frontend && npm run build` — passed with existing Vite/Tailwind warnings for mixed screen units, duplicate static/dynamic imports, and large chunks.
- `uv run pytest src/backend/base/langflow/tests/services/workspace src/backend/base/langflow/tests/api/v1/test_workspace.py src/backend/tests/unit/api/v1/test_workspace.py` — passed (334 tests, 1 existing Starlette/httpx deprecation warning).
- `uv run ruff check src/backend/base/langflow/tests/api/v1/test_workspace.py` — passed.

### Review notes

- The frontend streaming path uses the new workspace stream hook for persisted-run sends and for local-shell promotion follow-up sends.
- Local-shell promotion intentionally creates the run without `initialMessage`; the prompt is sent exactly once through `/messages/stream`, preventing duplicate user bubbles.
- Backend shared-session route tests now verify that shared/public routes pass both the public source flow id and the server-derived virtual flow id to service methods, matching the persistence namespace used by streamed messages.

## MainPanel conversation-first follow-up verification (2026-06-08)

This follow-up review updated the Agent Workspace page integration tests after center MainPanel tabs were removed. The tests now assert that the MainPanel center remains the conversation thread, while workspace tab state and supporting data queries are owned by the right Inspector and bottom TraceConsole surfaces.

### Commands run

- `cd src/frontend && npm test -- --runTestsByPath src/pages/AgentWorkspacePage/__tests__/index.test.tsx --runInBand` — passed (153 tests).
- `cd src/frontend && npm test -- --runTestsByPath src/pages/AgentWorkspacePage/__tests__/index.test.tsx src/pages/AgentWorkspacePage/components/RunMainPanel.test.tsx src/pages/AgentWorkspacePage/__tests__/conversation-components.test.tsx src/pages/AgentWorkspacePage/hooks/workspaceConversationStreamReducer.test.ts src/pages/AgentWorkspacePage/hooks/workspaceRunEventsReducer.test.ts --runInBand` — passed (5 suites, 239 tests).
- `cd src/frontend && npm run lint -- src/pages/AgentWorkspacePage/components/RunMainPanel.tsx src/pages/AgentWorkspacePage/components/ConversationThread.tsx src/pages/AgentWorkspacePage/hooks/workspaceConversationStreamReducer.ts src/pages/AgentWorkspacePage/components/RunMainPanel.test.tsx src/pages/AgentWorkspacePage/__tests__/conversation-components.test.tsx src/pages/AgentWorkspacePage/hooks/workspaceConversationStreamReducer.test.ts src/pages/AgentWorkspacePage/__tests__/index.test.tsx` — passed.
- `cd src/backend && uv run pytest tests/unit/services/workspace tests/unit/api/v1/test_workspace*.py` — failed because `tests/unit/services/workspace` does not exist in this checkout; rerun used the existing workspace API test file.
- `cd src/backend && uv run pytest tests/unit/api/v1/test_workspace.py` — passed (133 tests, 1 existing Starlette/httpx deprecation warning).
- `cd src/frontend && npm run build` — passed with existing Vite/Tailwind warnings for mixed screen units, duplicate static/dynamic imports, and large chunks.

### Review notes

- `index.test.tsx` no longer clicks or expects center MainPanel workspace tabs.
- Inspector tab clicks continue to drive `activeTab` and the supporting workspace query hooks.
- TopBar approval and notification shortcuts now assert Inspector tab routing while the MainPanel conversation remains rendered.
- Bottom TraceConsole tab changes remain independent from workspace `activeTab` and do not replace the center conversation.

## Workspace Messages Cancellation / Duplicate Refetch Fix

### Root cause

A legacy duplicate GET guard treated rapid workspace message refetches as duplicate requests and canceled legitimate `/workspace/runs/{run_id}/messages` updates. That cancellation path made fresh messages appear unreliable after send, retry, or session switching even when the backend had accepted and persisted the user message.

### Fix points

- Workspace run and shared-flow workspace endpoints are allowlisted from the duplicate GET cancellation guard so valid message and session refetches can complete.
- Canceled workspace message query errors are filtered before they reach `ConversationThread`, preventing cancellation noise from rendering as a user-facing conversation error.
- The send-success path now avoids an extra redundant message refetch and relies on the focused invalidation/refetch sequence that keeps the selected run synchronized.

### Test results

- Focused Jest: `npm test -- --runTestsByPath src/pages/AgentWorkspacePage/__tests__/index.test.tsx src/pages/AgentWorkspacePage/components/RunMainPanel.test.tsx src/pages/AgentWorkspacePage/__tests__/conversation-components.test.tsx src/pages/AgentWorkspacePage/hooks/workspaceRunEventsReducer.test.ts src/controllers/API/helpers/__tests__/check-duplicate-requests.test.ts --runInBand` — passed (225 tests).
- Focused lint: `npm run lint -- src/constants/constants.ts src/controllers/API/helpers/check-duplicate-requests.ts src/controllers/API/helpers/__tests__/check-duplicate-requests.test.ts src/pages/AgentWorkspacePage/index.tsx src/pages/AgentWorkspacePage/components/ConversationThread.tsx src/pages/AgentWorkspacePage/components/WorkspacePromptInput.tsx src/pages/AgentWorkspacePage/__tests__/index.test.tsx src/pages/AgentWorkspacePage/components/RunMainPanel.test.tsx src/pages/AgentWorkspacePage/__tests__/conversation-components.test.tsx` — passed.
- Build: `npm run build` — passed with existing Vite/Tailwind chunk-size and mixed-screen-unit warnings.
- Full Jest: `npm test -- --runInBand` — completed with the known unrelated `src/stores/__tests__/storeStore.test.ts` mock-hoisting failure; all other suites passed (309 passed, 1 failed; 4,428 tests passed).

### Manual validation

Manual browser validation is recommended after deployment with the same scenarios covered by the focused tests:

- New run send: submit the first prompt in a New run and confirm the user message persists and remains visible after the workspace messages refetch completes.
- Default Session / New run switching: switch between the persisted Default Session and a New run and confirm canceled-refetch errors do not appear in the conversation pane.
- Retry behavior: trigger a real messages error and confirm Retry still refetches messages while cancellation noise remains hidden.

### Backend note

The non-streaming backend `send_run_message` path persists the user message and does not itself generate an assistant response. End-to-end prompt execution now uses `POST /api/v1/workspace/runs/{run_id}/messages/stream`: it persists the user message, starts the playground/build pipeline, streams `message.delta` token frames into client-only partial assistant messages, emits complete `WorkspaceRunMessageRead` entries when persisted assistant/tool messages are observed, and invalidates the message query so the persisted transcript remains authoritative. Any execution behavior that depends on build-event matching or continuation remains adapter/pipeline-bound and should be validated with a real flow before claiming production assistant generation coverage.
