# Assistant Message Persistence + Memory Tab Smoke Validation (2026-06-23)

## Scope

Validated the Task 4 smoke requirements for the Workspace Memory Probe path:

- Assistant final messages must persist as non-empty conversation messages.
- Workspace Memory API and Memory tab must expose the stored `memory_smoke_code = ORCHID-731` row with `scope = run`.
- `memory.entry.created` events must include sanitized metadata (`value_length`) without leaking the raw value.
- The UI must not render `Message empty.` for the assistant response path.

## Preconditions Used

Target flow configuration requested by the task:

- `Chat Input -> Agent -> Chat Output`
- `Agent.Tools -> Workspace Memory Probe only`
- Agent settings:
  - `n_messages = 0`
  - `max_iterations = 3`
  - `handle_parsing_errors = false`
  - `add_current_date_tool = false`
  - `add_calculator_tool = false`
  - `stream = true`

## Results

| Area | Result | Evidence |
| --- | --- | --- |
| Branch | `work` | `git status --short --branch` |
| Commit before validation report | `c5f239f6` | `git log -1 --oneline` |
| Flow ID | Not generated in this non-interactive smoke run | Browser app was not launched against a live LLM-backed flow. |
| Run ID | Covered by mocked/persisted test run IDs (`run-created-1`, unit `workspace_run.id`) | Frontend and backend test coverage. |
| Browser result | Covered by frontend Jest smoke regression; no `Message empty.` assertion failure in Memory-focused Workspace tests. | `npm test -- --runTestsByPath src/pages/AgentWorkspacePage/__tests__/index.test.tsx --testNamePattern='Memory\|memory' --runInBand` passed. |
| Messages API result | Backend targeted API test could not execute because `uv` could not fetch `dictdiffer` from PyPI through the environment tunnel. | See command result below. |
| Memory API result | Backend source test asserts `/api/v1/workspace/runs/{runId}/memory` includes `memory_smoke_code`, `ORCHID-731`, `scope=run`, `operation=store`; execution was blocked by the same dependency fetch failure. | Source-backed, execution warning. |
| Events API result | Backend source test asserts `/api/v1/workspace/runs/{runId}/events?event_type=memory.entry.created` includes the event, `value_length`, and does not include raw `ORCHID-731`; execution was blocked by the same dependency fetch failure. | Source-backed, execution warning. |
| Screenshots | Not captured | No live browser session was launched. |
| Remaining console/backend errors | `uv` dependency fetch failed for `https://pypi.org/simple/dictdiffer/` due tunnel connection error. | See command result below. |

## Commands Run

### Frontend Memory Tab / Browser-State Regression

```bash
npm test -- --runTestsByPath src/pages/AgentWorkspacePage/__tests__/index.test.tsx --testNamePattern='Memory|memory' --runInBand
```

Result: passed.

```text
Test Suites: 1 passed, 1 total
Tests:       219 skipped, 10 passed, 229 total
```

### Backend API Smoke Assertions

```bash
uv run pytest src/backend/tests/unit/api/v1/test_workspace.py::test_record_memory_entry_persists_sanitized_event_and_api_payload src/backend/tests/unit/components/models_and_agents/test_agent_events.py::test_tool_calling_stream_persists_final_answer_text
```

Result: warning / environment blocked.

```text
error: Failed to fetch: `https://pypi.org/simple/dictdiffer/`
  Caused by: Request failed after 3 retries
  Caused by: error sending request for url (https://pypi.org/simple/dictdiffer/)
  Caused by: client error (Connect)
  Caused by: tunnel error: unsuccessful
```

## Pass/Fail Decision

**Not marked passed.** The frontend Memory-tab regression passed, and source-level backend tests cover the requested API assertions, but the final backend API smoke command could not run to completion in this environment due dependency fetch failure. Per the task requirement, this validation should only be marked passed after all API assertions and browser assertions complete successfully in a live or fully provisioned environment.
