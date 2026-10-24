import { TEST_AGENT_WORKSPACE_RUN } from "../__fixtures__/agentWorkspaceRunFixtures";
import type { WorkspaceRunEventsReduction } from "./workspaceRunEventsReducer";
import {
  applyWorkspaceRunEventReduction,
  reduceWorkspaceRunEvent,
} from "./workspaceRunEventsReducer";

describe("workspaceRunEventsReducer", () => {
  it.each([false, true])(
    "applies task snapshots immediately to shared run state (nested=%s)",
    (nested) => {
      const stages = [
        {
          id: "schema-task",
          label: "Retrieve",
          status: "ACTIVE",
          taskLabel: "PostgreSQL schema discovery",
        },
      ];
      const reduction = reduceWorkspaceRunEvent(
        {
          type: "run.stage.updated",
          data: JSON.stringify({
            run_id: "run-1",
            payload: nested ? { payload: { stages } } : { stages },
          }),
        },
        "run-1",
      );
      const runs = applyWorkspaceRunEventReduction(
        { "run-1": { ...TEST_AGENT_WORKSPACE_RUN, id: "run-1", stages: [] } },
        reduction,
      );
      expect(runs["run-1"].stages).toEqual(stages);
      expect(reduction.shouldRefetchRunDetail).toBe(true);
      expect(reduction.shouldRefetchTopBar).toBe(true);
    },
  );

  const refetchFlags = [
    "shouldRefetchRunDetail",
    "shouldRefetchTopBar",
    "shouldRefetchMessages",
    "shouldRefetchTrace",
    "shouldRefetchTraceSummary",
    "shouldRefetchGuardrails",
    "shouldRefetchEvidence",
    "shouldRefetchMemory",
    "shouldRefetchOps",
    "shouldRefetchEvents",
    "shouldRefetchSharedSessions",
  ] as const satisfies ReadonlyArray<keyof WorkspaceRunEventsReduction>;

  const expectRefetchFlags = (
    reduction: WorkspaceRunEventsReduction,
    expectedTruthyFlags: ReadonlyArray<(typeof refetchFlags)[number]> = [],
  ) => {
    for (const flag of refetchFlags) {
      if (expectedTruthyFlags.includes(flag)) {
        expect(reduction[flag]).toBe(true);
      } else {
        expect(reduction[flag]).toBeFalsy();
      }
    }
  };

  const expectNoRefetchFlags = (reduction: WorkspaceRunEventsReduction) => {
    expectRefetchFlags(reduction);
  };

  const messagePayload = (eventType: string) => ({
    type: eventType,
    data: JSON.stringify({
      runId: "run-1",
      payload: {
        message: {
          id: `${eventType}-message-1`,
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
  });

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
    {
      eventType: "trace.event.created",
      expectedTruthyFlags: [
        "shouldRefetchTrace",
        "shouldRefetchTraceSummary",
        "shouldRefetchTopBar",
      ],
    },
    {
      eventType: "guardrail.check.updated",
      expectedTruthyFlags: [
        "shouldRefetchGuardrails",
        "shouldRefetchRunDetail",
        "shouldRefetchTopBar",
      ],
    },
    {
      eventType: "evidence.source.created",
      expectedTruthyFlags: ["shouldRefetchEvidence", "shouldRefetchRunDetail"],
    },
    {
      eventType: "approval.created",
      expectedTruthyFlags: [
        "shouldRefetchRunDetail",
        "shouldRefetchTopBar",
        "shouldRefetchEvents",
      ],
    },
    {
      eventType: "approval.resolved",
      expectedTruthyFlags: [
        "shouldRefetchRunDetail",
        "shouldRefetchTopBar",
        "shouldRefetchEvents",
      ],
    },
    {
      eventType: "memory.entry.created",
      expectedTruthyFlags: [
        "shouldRefetchMemory",
        "shouldRefetchRunDetail",
        "shouldRefetchEvents",
      ],
    },
    {
      eventType: "ops.metric.updated",
      expectedTruthyFlags: ["shouldRefetchOps", "shouldRefetchTopBar"],
    },
    {
      eventType: "run.status.updated",
      expectedTruthyFlags: ["shouldRefetchRunDetail", "shouldRefetchTopBar"],
    },
    {
      eventType: "run.stage.updated",
      expectedTruthyFlags: ["shouldRefetchRunDetail", "shouldRefetchTopBar"],
    },
    {
      eventType: "workspace.build.started",
      expectedTruthyFlags: [
        "shouldRefetchRunDetail",
        "shouldRefetchTopBar",
        "shouldRefetchEvents",
      ],
    },
    {
      eventType: "run.completed",
      expectedTruthyFlags: ["shouldRefetchRunDetail", "shouldRefetchTopBar"],
    },
    {
      eventType: "run.failed",
      expectedTruthyFlags: ["shouldRefetchRunDetail", "shouldRefetchTopBar"],
    },
    {
      eventType: "message.created",
      event: messagePayload("message.created"),
      expectedTruthyFlags: ["shouldRefetchMessages"],
      expectedMessageId: "message.created-message-1",
    },
    {
      eventType: "message.completed",
      event: messagePayload("message.completed"),
      expectedTruthyFlags: ["shouldRefetchMessages"],
      expectedMessageId: "message.completed-message-1",
    },
    {
      eventType: "message.delta",
      event: {
        type: "message.delta",
        data: JSON.stringify({ runId: "run-1", delta: "partial response" }),
      },
      expectedTruthyFlags: [],
      expectedMessageId: "streaming-assistant-run-1",
    },
  ] satisfies Array<{
    eventType: string;
    event?: Parameters<typeof reduceWorkspaceRunEvent>[0];
    expectedTruthyFlags: ReadonlyArray<(typeof refetchFlags)[number]>;
    expectedMessageId?: string;
  }>)(
    "maps $eventType to the narrow reducer refetch contract",
    ({ eventType, event, expectedTruthyFlags, expectedMessageId }) => {
      const reduction = reduceWorkspaceRunEvent(
        event ?? { type: eventType, data: JSON.stringify({ runId: "run-1" }) },
        "run-1",
      );

      expect(reduction.known).toBe(true);
      expect(reduction.isCurrentRun).toBe(true);
      expectRefetchFlags(reduction, expectedTruthyFlags);

      if (expectedMessageId) {
        expect(reduction.message?.id).toBe(expectedMessageId);
      }
    },
  );

  it.each([
    ["session.promoted", []],
    ["session.renamed", ["shouldRefetchRunDetail", "shouldRefetchTopBar"]],
    ["session.deleted", ["shouldRemoveSession"]],
    ["session.archived", ["shouldArchiveSession"]],
  ] as const)(
    "keeps %s lifecycle changes from invalidating inspector/data tabs",
    (eventType, expectedLifecycleFlags) => {
      const reduction = reduceWorkspaceRunEvent(
        {
          type: eventType,
          data: JSON.stringify({
            runId: "run-1",
            payload: {
              session: {
                id: "session-1",
                title: "Session 1",
                agentName: "Agent",
                timeLabel: "Now",
                runId: "run-1",
                status: "RUNNING",
              },
            },
          }),
        },
        "run-1",
      );

      expect(reduction.known).toBe(true);
      expect(reduction.session?.id).toBe("session-1");
      const lifecycleFlags = expectedLifecycleFlags as readonly string[];
      const expectedRefetchFlags = expectedLifecycleFlags.filter(
        (flag) =>
          flag !== "shouldRemoveSession" && flag !== "shouldArchiveSession",
      );
      expectRefetchFlags(reduction, [
        "shouldRefetchSharedSessions",
        ...expectedRefetchFlags,
      ]);
      if (eventType === "session.renamed") {
        expect(reduction.sessionHasStatus).toBe(true);
      }
      expect(reduction.shouldRemoveSession).toBe(
        lifecycleFlags.includes("shouldRemoveSession") ? true : undefined,
      );
      expect(reduction.shouldArchiveSession).toBe(
        lifecycleFlags.includes("shouldArchiveSession") ? true : undefined,
      );
    },
  );

  it("parses minimal session.renamed payload aliases and patches run titles", () => {
    const reduction = reduceWorkspaceRunEvent(
      {
        type: "session.renamed",
        data: JSON.stringify({
          payload: {
            session: {
              id: "session-1",
              title: "Generated Title",
              agent_name: "Agent",
              run_id: "run-1",
              is_default: true,
            },
          },
        }),
      },
      "run-1",
    );

    expect(reduction.runId).toBe("run-1");
    expect(reduction.session).toMatchObject({
      id: "session-1",
      title: "Generated Title",
      agentName: "Agent",
      runId: "run-1",
      isDefault: true,
    });
    expect(reduction.shouldRefetchRunDetail).toBe(true);
    expect(reduction.shouldRefetchTopBar).toBe(true);

    const currentRun = {
      ...TEST_AGENT_WORKSPACE_RUN,
      id: "run-1",
      title: "Old Title",
    };

    expect(
      applyWorkspaceRunEventReduction(
        { [currentRun.id]: currentRun },
        reduction,
      )[currentRun.id].title,
    ).toBe("Generated Title");
  });

  it("handles live session.renamed events and requests title cache sync", () => {
    const reduction = reduceWorkspaceRunEvent(
      {
        type: "session.renamed",
        data: JSON.stringify({
          event: "session.renamed",
          run_id: "run-1",
          payload: {
            session: {
              id: "session-1",
              title: "Generated title",
              agentName: "agent",
              timeLabel: "now",
              runId: "run-1",
              status: "RUNNING",
            },
            source: "ai",
          },
        }),
      },
      "run-1",
    );

    expect(reduction.session).toMatchObject({
      id: "session-1",
      title: "Generated title",
      agentName: "agent",
      timeLabel: "now",
      runId: "run-1",
      status: "RUNNING",
    });
    expect(reduction.shouldRefetchSharedSessions).toBe(true);
    expect(reduction.shouldRefetchRunDetail).toBe(true);
    expect(reduction.shouldRefetchTopBar).toBe(true);
  });

  it("parses persisted session.renamed envelopes with nested payload.session", () => {
    const reduction = reduceWorkspaceRunEvent(
      {
        type: "session.renamed",
        data: JSON.stringify({
          event: "session.renamed",
          run_id: "run-1",
          payload: {
            id: "event-1",
            event_type: "session.renamed",
            payload: {
              session: {
                id: "session-1",
                title: "Replayed Generated Title",
                runId: "run-1",
                status: "RUNNING",
                timeLabel: "now",
              },
              source: "ai",
              model: { provider: "openai", name: "gpt-test" },
            },
          },
        }),
      },
      "run-1",
    );

    expect(reduction.runId).toBe("run-1");
    expect(reduction.session).toMatchObject({
      id: "session-1",
      title: "Replayed Generated Title",
      runId: "run-1",
      status: "RUNNING",
      timeLabel: "now",
    });
    expect(reduction.sessionHasStatus).toBe(true);
    expect(reduction.shouldRefetchSharedSessions).toBe(true);
    expect(reduction.shouldRefetchRunDetail).toBe(true);
    expect(reduction.shouldRefetchTopBar).toBe(true);
  });

  it("parses persisted session.renamed envelopes with nested payload title", () => {
    const reduction = reduceWorkspaceRunEvent(
      {
        type: "session.renamed",
        data: JSON.stringify({
          event: "session.renamed",
          run_id: "run-1",
          payload: {
            payload: {
              id: "session-1",
              title: "Nested Title",
              run_id: "run-1",
            },
          },
        }),
      },
      "run-1",
    );

    expect(reduction.runId).toBe("run-1");
    expect(reduction.session).toMatchObject({
      id: "session-1",
      title: "Nested Title",
      runId: "run-1",
    });
    expect(reduction.shouldRefetchSharedSessions).toBe(true);
  });

  it("falls back to shared session refetch for malformed session.renamed payloads", () => {
    const reduction = reduceWorkspaceRunEvent(
      {
        type: "session.renamed",
        data: JSON.stringify({
          runId: "run-1",
          payload: { title: "Missing session id" },
        }),
      },
      "run-1",
    );

    expect(reduction.known).toBe(true);
    expect(reduction.session).toBeUndefined();
    expect(reduction.shouldRefetchSharedSessions).toBe(true);
    expect(reduction.shouldRefetchRunDetail).toBe(true);
    expect(reduction.shouldRefetchTopBar).toBe(true);
    expect(reduction.sessionHasStatus).toBe(false);
  });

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
      ...TEST_AGENT_WORKSPACE_RUN,
      id: "run-unaffected",
      title: "Unchanged run",
    };
    const currentRun = {
      ...TEST_AGENT_WORKSPACE_RUN,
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
      ...TEST_AGENT_WORKSPACE_RUN,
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
