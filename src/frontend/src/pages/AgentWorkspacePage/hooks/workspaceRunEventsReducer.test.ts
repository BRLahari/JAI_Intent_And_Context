import { MOCK_AGENT_WORKSPACE_RUN } from "../__fixtures__/agentWorkspaceRunFixtures";
import {
  applyWorkspaceRunEventReduction,
  reduceWorkspaceRunEvent,
} from "./workspaceRunEventsReducer";

describe("workspaceRunEventsReducer", () => {
  const expectNoRefetchFlags = (reduction: { [key: string]: unknown }) => {
    expect(reduction.shouldRefetchRunDetail).toBeUndefined();
    expect(reduction.shouldRefetchTopBar).toBeUndefined();
    expect(reduction.shouldRefetchMessages).toBeUndefined();
    expect(reduction.shouldRefetchTrace).toBeUndefined();
    expect(reduction.shouldRefetchTraceSummary).toBeUndefined();
    expect(reduction.shouldRefetchGuardrails).toBeUndefined();
    expect(reduction.shouldRefetchMemory).toBeUndefined();
    expect(reduction.shouldRefetchOps).toBeUndefined();
    expect(reduction.shouldRefetchEvents).toBeUndefined();
    expect(reduction.shouldRefetchSharedSessions).toBeUndefined();
  };

  it("ignores malformed event JSON without throwing", () => {
    const reduction = reduceWorkspaceRunEvent(
      { type: "run.status.updated", data: "{" },
      "run-1",
    );

    expect(reduction.known).toBe(false);
    expect(reduction.malformed).toBe(true);
    expect(reduction.runId).toBeUndefined();
    expect(reduction.payload).toEqual({});
    expectNoRefetchFlags(reduction);
  });

  it("tolerates non-object event JSON without throwing", () => {
    const reduction = reduceWorkspaceRunEvent(
      { type: "run.status.updated", data: JSON.stringify(["run-1"]) },
      "run-1",
    );

    expect(reduction.known).toBe(true);
    expect(reduction.malformed).toBe(false);
    expect(reduction.runId).toBeUndefined();
  });

  it("tolerates unknown event types", () => {
    const reduction = reduceWorkspaceRunEvent(
      { type: "workspace.unknown", data: JSON.stringify({ runId: "run-1" }) },
      "run-1",
    );

    expect(reduction.known).toBe(false);
    expect(reduction.runId).toBe("run-1");
  });

  it.each(["run.branched", "run.branch.created"])(
    "recognizes %s and refetches branch run detail plus shared sessions",
    (eventType) => {
      const reduction = reduceWorkspaceRunEvent(
        {
          type: eventType,
          data: JSON.stringify({
            runId: "parent-run-1",
            payload: { childRunId: "child-run-1" },
          }),
        },
        "child-run-1",
      );

      expect(reduction.known).toBe(true);
      expect(reduction.runId).toBe("child-run-1");
      expect(reduction.isCurrentRun).toBe(true);
      expect(reduction.shouldRefetchRunDetail).toBe(true);
      expect(reduction.shouldRefetchSharedSessions).toBe(true);
    },
  );

  it.each([
    ["childRunId", "child-run-camel"],
    ["child_run_id", "child-run-snake"],
    ["branchRunId", "branch-run-camel"],
    ["branch_run_id", "branch-run-snake"],
  ])("parses branch child run id alias %s", (fieldName, expectedRunId) => {
    const reduction = reduceWorkspaceRunEvent(
      {
        type: "run.branched",
        data: JSON.stringify({
          runId: "parent-run-1",
          payload: { [fieldName]: expectedRunId },
        }),
      },
      expectedRunId,
    );

    expect(reduction.runId).toBe(expectedRunId);
    expect(reduction.shouldRefetchRunDetail).toBe(true);
  });

  it("parses complete message.created payloads", () => {
    const reduction = reduceWorkspaceRunEvent(
      {
        type: "message.created",
        data: JSON.stringify({
          runId: "run-1",
          payload: {
            message: {
              id: "message-1",
              sessionId: "session-1",
              timestamp: "2026-01-03T12:03:00Z",
              sender: "User",
              senderName: "User",
              text: "Hello",
              files: [],
              error: false,
              edit: false,
              category: "message",
              contentBlocks: [],
            },
          },
        }),
      },
      "run-1",
    );

    expect(reduction.known).toBe(true);
    expect(reduction.isCurrentRun).toBe(true);
    expect(reduction.message?.id).toBe("message-1");
    expect(reduction.shouldRefetchMessages).toBe(true);
  });

  it.each([
    "run.created",
    "run.stage.updated",
    "run.status.updated",
    "run.completed",
    "run.failed",
    "approval.created",
    "approval.resolved",
    "ops.metric.updated",
    "trace.event.created",
    "guardrail.check.updated",
  ])("marks %s for TopBar summary refetch", (eventType) => {
    const reduction = reduceWorkspaceRunEvent(
      { type: eventType, data: JSON.stringify({ runId: "run-1" }) },
      "run-1",
    );

    expect(reduction.shouldRefetchTopBar).toBe(true);
  });

  it("marks memory.entry.created for memory and event refetches only", () => {
    const reduction = reduceWorkspaceRunEvent(
      {
        type: "memory.entry.created",
        data: JSON.stringify({ runId: "run-1" }),
      },
      "run-1",
    );

    expect(reduction.known).toBe(true);
    expect(reduction.shouldRefetchMemory).toBe(true);
    expect(reduction.shouldRefetchEvents).toBe(true);
    expect(reduction.shouldRefetchRunDetail).toBeUndefined();
    expect(reduction.shouldRefetchTopBar).toBeUndefined();
    expect(reduction.shouldRefetchMessages).toBeUndefined();
    expect(reduction.shouldRefetchTrace).toBeUndefined();
    expect(reduction.shouldRefetchTraceSummary).toBeUndefined();
    expect(reduction.shouldRefetchGuardrails).toBeUndefined();
    expect(reduction.shouldRefetchOps).toBeUndefined();
    expect(reduction.shouldRefetchSharedSessions).toBeUndefined();
  });

  it.each(["approval.created", "approval.resolved"])(
    "marks %s for approval-related query refetches",
    (eventType) => {
      const reduction = reduceWorkspaceRunEvent(
        { type: eventType, data: JSON.stringify({ runId: "run-1" }) },
        "run-1",
      );

      expect(reduction.shouldRefetchRunDetail).toBe(true);
      expect(reduction.shouldRefetchTopBar).toBe(true);
      expect(reduction.shouldRefetchEvents).toBe(true);
    },
  );

  it("marks error messages for TopBar summary refetch because they affect attention counts", () => {
    const reduction = reduceWorkspaceRunEvent(
      {
        type: "message.created",
        data: JSON.stringify({
          runId: "run-1",
          payload: {
            message: {
              id: "message-error-1",
              sessionId: "session-1",
              timestamp: "2026-01-03T12:03:00Z",
              sender: "Assistant",
              senderName: "Assistant",
              text: "Tool failed",
              files: [],
              error: true,
              edit: false,
              category: "message",
              contentBlocks: [],
            },
          },
        }),
      },
      "run-1",
    );

    expect(reduction.shouldRefetchTopBar).toBe(true);
  });

  it("does not refetch TopBar summary for non-error messages that do not affect notification attention", () => {
    const reduction = reduceWorkspaceRunEvent(
      {
        type: "message.created",
        data: JSON.stringify({
          runId: "run-1",
          payload: {
            message: {
              id: "message-ok-1",
              sessionId: "session-1",
              timestamp: "2026-01-03T12:03:00Z",
              sender: "Assistant",
              senderName: "Assistant",
              text: "Tool completed",
              files: [],
              error: false,
              edit: false,
              category: "message",
              contentBlocks: [],
            },
          },
        }),
      },
      "run-1",
    );

    expect(reduction.shouldRefetchTopBar).toBe(false);
  });

  it("applies stream reductions by replacing only the affected run data fields", () => {
    const unaffectedRun = {
      ...MOCK_AGENT_WORKSPACE_RUN,
      id: "run-unaffected",
      title: "Unchanged run",
    };
    const currentRun = {
      ...MOCK_AGENT_WORKSPACE_RUN,
      id: "run-1",
      status: "RUNNING" as const,
      traceEvents: [],
    };
    const currentRuns = {
      [currentRun.id]: currentRun,
      [unaffectedRun.id]: unaffectedRun,
    };
    const reduction = reduceWorkspaceRunEvent(
      {
        type: "trace.event.created",
        data: JSON.stringify({
          runId: "run-1",
          payload: {
            traceEvent: {
              id: "trace-event-1",
              timestamp: "2026-01-03T12:04:00Z",
              laneId: "trace",
              level: "info",
              message: "Streamed trace event",
            },
          },
        }),
      },
      "run-1",
    );

    const nextRuns = applyWorkspaceRunEventReduction(currentRuns, reduction);

    expect(nextRuns).not.toBe(currentRuns);
    expect(nextRuns[unaffectedRun.id]).toBe(unaffectedRun);
    expect(nextRuns[currentRun.id]).not.toBe(currentRun);
    expect(nextRuns[currentRun.id]).toEqual({
      ...currentRun,
      traceEvents: [
        {
          id: "trace-event-1",
          timestamp: "2026-01-03T12:04:00Z",
          laneId: "trace",
          level: "info",
          message: "Streamed trace event",
        },
      ],
    });
    expect(nextRuns[currentRun.id].metrics).toBe(currentRun.metrics);
    expect(nextRuns[currentRun.id].trace).toBe(currentRun.trace);
  });

  it("returns the existing workspace run map for duplicate streamed trace events", () => {
    const existingTraceEvent = {
      id: "trace-event-1",
      timestamp: "2026-01-03T12:04:00Z",
      laneId: "trace",
      level: "info" as const,
      message: "Streamed trace event",
    };
    const currentRun = {
      ...MOCK_AGENT_WORKSPACE_RUN,
      id: "run-1",
      traceEvents: [existingTraceEvent],
    };
    const currentRuns = { [currentRun.id]: currentRun };
    const reduction = reduceWorkspaceRunEvent(
      {
        type: "trace.event.created",
        data: JSON.stringify({
          runId: "run-1",
          payload: { traceEvent: existingTraceEvent },
        }),
      },
      "run-1",
    );

    expect(applyWorkspaceRunEventReduction(currentRuns, reduction)).toBe(
      currentRuns,
    );
  });
});
