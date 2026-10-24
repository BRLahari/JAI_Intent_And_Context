import { createWorkspaceEventReplayGuard } from "./workspaceEventReplayGuard";

const event = (
  type: string,
  timestamp: string,
  payload: Record<string, unknown>,
) => ({
  type,
  data: JSON.stringify({ event: type, timestamp, payload }),
});

it("keeps the current snapshot instead of replaying earlier task states", () => {
  const accept = createWorkspaceEventReplayGuard();
  expect(
    accept(
      event("run.created", "2026-10-19T12:00:00Z", {
        id: "run-1",
        updated_at: "2026-10-19T13:00:00Z",
        status: "COMPLETED",
      }),
    ),
  ).toBe(true);
  expect(
    accept(
      event("run.status.updated", "2026-10-19T12:30:00Z", {
        id: "old-running",
        payload: { status: "RUNNING" },
      }),
    ),
  ).toBe(false);
  expect(
    accept(
      event("run.stage.updated", "2026-10-19T12:59:00Z", {
        id: "old-tasks",
        payload: { stages: [] },
      }),
    ),
  ).toBe(false);
  expect(
    accept(
      event("run.status.updated", "2026-10-19T13:00:00Z", {
        id: "old-done",
        payload: { status: "COMPLETED" },
      }),
    ),
  ).toBe(false);
});

it("ignores repeated events on reconnect but accepts a new execution of the same run", () => {
  const accept = createWorkspaceEventReplayGuard();
  const snapshot = event("run.created", "2026-10-19T12:00:00Z", {
    id: "run-1",
    updatedAt: "2026-10-19T13:00:00Z",
  });
  expect(accept(snapshot)).toBe(true);
  expect(accept(snapshot)).toBe(false);
  const live = event("run.stage.updated", "2026-10-19T13:01:00Z", {
    id: "new-task",
    payload: { stages: [] },
  });
  expect(accept(live)).toBe(true);
  expect(accept(live)).toBe(false);
  expect(
    accept(
      event("run.created", "2026-10-19T12:00:00Z", {
        id: "run-1",
        updatedAt: "2026-10-19T13:02:00Z",
      }),
    ),
  ).toBe(true);
  expect(
    accept(
      event("run.status.updated", "2026-10-19T13:03:00Z", {
        id: "new-execution",
        payload: { status: "RUNNING" },
      }),
    ),
  ).toBe(true);
});

it("keeps historical trace records while deduplicating their replay", () => {
  const accept = createWorkspaceEventReplayGuard();
  accept(
    event("run.created", "2026-10-19T12:00:00Z", {
      id: "run-1",
      updated_at: "2026-10-19T13:00:00Z",
    }),
  );
  const trace = event("trace.event.created", "2026-10-19T12:30:00Z", {
    id: "trace-1",
  });
  expect(accept(trace)).toBe(true);
  expect(accept(trace)).toBe(false);
});
