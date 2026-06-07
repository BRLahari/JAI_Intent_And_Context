# MainPanel comprehensive test report

_Last updated: 2026-06-06_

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
- Keeps existing local promotion, persisted follow-up, stream, tab, and run action coverage passing against the new composer gate.

## Verification command

```bash
npm test -- --runTestsByPath src/pages/AgentWorkspacePage/__tests__/conversation-components.test.tsx src/pages/AgentWorkspacePage/components/RunMainPanel.test.tsx src/pages/AgentWorkspacePage/__tests__/index.test.tsx --runInBand
```
