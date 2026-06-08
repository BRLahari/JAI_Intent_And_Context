import type {
  WorkspaceRunMessageListResponse,
  WorkspaceRunMessageRead,
} from "@/controllers/API/queries/workspace";
import { reduceWorkspaceConversationStreamEvent } from "./workspaceConversationStreamReducer";

const buildMessage = (
  overrides: Partial<WorkspaceRunMessageRead> = {},
): WorkspaceRunMessageRead => ({
  id: "message-1",
  flowId: null,
  sessionId: "session-1",
  timestamp: "2026-01-03T12:03:00Z",
  actor: "assistant",
  sender: "assistant",
  senderName: "assistant",
  text: "Hello",
  files: [],
  error: false,
  edit: false,
  category: "message",
  contentBlocks: [],
  sessionMetadata: null,
  ...overrides,
});

const buildMessageList = (
  items: WorkspaceRunMessageRead[] = [],
): WorkspaceRunMessageListResponse => ({
  items,
  nextCursor: null,
});

const buildEvent = (type: string, payload: Record<string, unknown>) => ({
  type,
  data: JSON.stringify({
    event: type,
    run_id: "run-1",
    timestamp: "2026-01-03T12:04:00Z",
    payload,
  }),
});

describe("workspaceConversationStreamReducer", () => {
  it("appends new message.created entries and deduplicates repeats by message id", () => {
    const currentMessages = buildMessageList([
      buildMessage({ id: "message-1", text: "Existing" }),
    ]);
    const created = buildMessage({ id: "message-2", text: "Created" });

    const appendReduction = reduceWorkspaceConversationStreamEvent(
      currentMessages,
      buildEvent("message.created", { message: created }),
    );
    const dedupeReduction = reduceWorkspaceConversationStreamEvent(
      appendReduction.messages,
      buildEvent("message.created", { message: created }),
    );

    expect(appendReduction.messages?.items).toHaveLength(2);
    expect(appendReduction.messages?.items[1]).toEqual(created);
    expect(dedupeReduction.messages?.items).toHaveLength(2);
    expect(
      dedupeReduction.messages?.items.filter(
        (message) => message.id === "message-2",
      ),
    ).toHaveLength(1);
  });

  it("creates a client-only assistant partial from the first message.delta", () => {
    const reduction = reduceWorkspaceConversationStreamEvent(
      buildMessageList(),
      buildEvent("message.delta", {
        message_id: "assistant-message-1",
        session_id: "session-1",
        delta: "Partial",
      }),
    );

    expect(reduction.messages?.items).toHaveLength(1);
    expect(reduction.messages?.items[0]).toMatchObject({
      id: "assistant-message-1",
      sessionId: "session-1",
      actor: "assistant",
      text: "Partial",
      streaming: true,
      clientOnly: true,
    });
  });
  it("replaces duplicate message.created entries by message id", () => {
    const currentMessages = buildMessageList([
      buildMessage({ id: "message-1", text: "Original" }),
    ]);
    const replacement = buildMessage({ id: "message-1", text: "Persisted" });

    const reduction = reduceWorkspaceConversationStreamEvent(
      currentMessages,
      buildEvent("message.created", { ...replacement }),
    );

    expect(reduction.messages?.items).toHaveLength(1);
    expect(reduction.messages?.items[0]).toMatchObject({
      id: "message-1",
      text: "Persisted",
    });
  });

  it("appends multiple message.delta chunks to one assistant partial message", () => {
    const firstReduction = reduceWorkspaceConversationStreamEvent(
      buildMessageList(),
      buildEvent("message.delta", {
        message_id: "assistant-message-1",
        session_id: "session-1",
        delta: "Hello",
      }),
    );
    const secondReduction = reduceWorkspaceConversationStreamEvent(
      firstReduction.messages,
      buildEvent("message.delta", {
        message_id: "assistant-message-1",
        session_id: "session-1",
        delta: " world",
      }),
    );

    expect(secondReduction.messages?.items).toHaveLength(1);
    expect(secondReduction.messages?.items[0]).toMatchObject({
      id: "assistant-message-1",
      actor: "assistant",
      text: "Hello world",
      streaming: true,
      clientOnly: true,
    });
  });

  it("replaces a client-only partial message with the completed backend message", () => {
    const partialReduction = reduceWorkspaceConversationStreamEvent(
      buildMessageList(),
      buildEvent("message.delta", {
        messageId: "assistant-message-1",
        sessionId: "session-1",
        delta: "Partial text",
      }),
    );
    const completedMessage = buildMessage({
      id: "assistant-message-1",
      text: "Completed text",
      timestamp: "2026-01-03T12:05:00Z",
    });

    const completedReduction = reduceWorkspaceConversationStreamEvent(
      partialReduction.messages,
      buildEvent("message.completed", { ...completedMessage }),
    );

    expect(completedReduction.messages?.items).toHaveLength(1);
    expect(completedReduction.messages?.items[0]).toEqual(completedMessage);
    expect(completedReduction.messages?.items[0]).not.toHaveProperty(
      "streaming",
    );
    expect(completedReduction.messages?.items[0]).not.toHaveProperty(
      "clientOnly",
    );
  });

  it("creates one deduplicated error message for workspace.error events", () => {
    const firstReduction = reduceWorkspaceConversationStreamEvent(
      buildMessageList(),
      buildEvent("workspace.error", {
        id: "workspace-error-run-1",
        session_id: "session-1",
        error: "Tool failed",
      }),
    );
    const secondReduction = reduceWorkspaceConversationStreamEvent(
      firstReduction.messages,
      buildEvent("workspace.error", {
        id: "workspace-error-run-1",
        session_id: "session-1",
        error: "Tool failed again",
      }),
    );

    expect(secondReduction.error).toBe("Tool failed again");
    expect(secondReduction.messages?.items).toHaveLength(1);
    expect(secondReduction.messages?.items[0]).toMatchObject({
      id: "workspace-error-run-1",
      text: "Tool failed again",
      error: true,
      category: "error",
      clientOnly: true,
    });
  });

  it("exposes run.status.updated values without changing messages", () => {
    const currentMessages = buildMessageList([buildMessage()]);

    const reduction = reduceWorkspaceConversationStreamEvent(
      currentMessages,
      buildEvent("run.status.updated", { status: "COMPLETED" }),
    );

    expect(reduction.status).toBe("COMPLETED");
    expect(reduction.messages).toBeUndefined();
  });
});
