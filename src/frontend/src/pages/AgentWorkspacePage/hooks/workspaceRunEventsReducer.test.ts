import { reduceWorkspaceRunEvent } from "./workspaceRunEventsReducer";

describe("workspaceRunEventsReducer", () => {
  it("ignores malformed event JSON without throwing", () => {
    const reduction = reduceWorkspaceRunEvent(
      { type: "run.status.updated", data: "{" },
      "run-1",
    );

    expect(reduction.malformed).toBe(true);
    expect(reduction.known).toBe(true);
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
});
