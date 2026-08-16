import type { ConversationMessage } from "@/features/conversation/contracts/conversationTypes";
import { normalizeInspectorConversation } from "./normalizeInspectorConversation";

const buildMessage = (
  overrides: Partial<ConversationMessage> = {},
): ConversationMessage => ({
  id: "message-1",
  flowId: "flow-1",
  sessionId: "session-a",
  runId: "run-internal",
  role: "assistant",
  senderName: "Internal Agent",
  text: "Approved answer",
  files: [],
  contentBlocks: [],
  timestamp: "2026-07-10T12:00:00.000Z",
  category: "message",
  ...overrides,
});

describe("normalizeInspectorConversation", () => {
  it("projects only approved selected-session user and assistant messages in source order", () => {
    const conversation = normalizeInspectorConversation({
      activeSourceFlowId: "flow-1",
      activeSessionId: "session-a",
      resolvedSourceFlowId: "flow-1",
      resolvedSessionId: "session-a",
      messages: [
        buildMessage({
          id: "user-message-id",
          role: "user",
          senderName: "Pat",
          text: "First visible user message",
        }),
        buildMessage({
          id: "system-message-id",
          role: "system",
          text: "SYSTEM_TOKEN_SHOULD_NOT_RENDER",
        }),
        buildMessage({
          id: "assistant-message-id",
          role: "assistant",
          text: "Second visible assistant message",
          streaming: true,
        }),
      ],
    });

    expect(conversation?.messages).toEqual([
      expect.objectContaining({
        role: "user",
        senderLabel: "You",
        body: ["First visible user message"],
        status: "complete",
        timestamp: "2026-07-10T12:00:00.000Z",
      }),
      expect.objectContaining({
        role: "assistant",
        senderLabel: "Assistant",
        body: ["Second visible assistant message"],
        status: "streaming",
      }),
    ]);
    expect(JSON.stringify(conversation)).not.toContain("user-message-id");
    expect(JSON.stringify(conversation)).not.toContain("run-internal");
    expect(JSON.stringify(conversation)).not.toContain(
      "SYSTEM_TOKEN_SHOULD_NOT_RENDER",
    );
  });

  it("fails closed when active and resolved source or session identity differs", () => {
    const messages = [buildMessage({ text: "Session A secret" })];

    expect(
      normalizeInspectorConversation({
        activeSourceFlowId: "flow-1",
        activeSessionId: "session-b",
        resolvedSourceFlowId: "flow-1",
        resolvedSessionId: "session-a",
        messages,
      }),
    ).toBeUndefined();
    expect(
      normalizeInspectorConversation({
        activeSourceFlowId: "flow-2",
        activeSessionId: "session-a",
        resolvedSourceFlowId: "flow-1",
        resolvedSessionId: "session-a",
        messages,
      }),
    ).toBeUndefined();
    expect(
      normalizeInspectorConversation({
        activeSourceFlowId: "flow-1",
        activeSessionId: undefined,
        resolvedSourceFlowId: "flow-1",
        resolvedSessionId: "default-session",
        messages,
      }),
    ).toBeUndefined();
  });

  it("removes hidden reasoning, unsafe categories, raw errors, identifiers, paths, urls, and metadata", () => {
    const conversation = normalizeInspectorConversation({
      activeSourceFlowId: "flow-1",
      activeSessionId: "session-a",
      resolvedSourceFlowId: "flow-1",
      resolvedSessionId: "session-a",
      messages: [
        buildMessage({
          id: "5f8b7d89-82af-4b3d-82ef-4f637f124888",
          text: [
            "Visible answer",
            "<THINK>private chain of thought</THINK>",
            "https://internal.example.invalid/request",
            "Traceback (most recent call last): stack secret",
          ].join("\n"),
          error: true,
          files: [
            {
              attachmentId: "attachment-secret-id",
              filePath: "C:\\Users\\admin\\secret\\report.pdf",
              name: "..\\..\\secret\\report.pdf",
            },
          ],
          properties: {
            backendUrl: "https://internal.example.invalid/api",
            rawError: "database password leaked",
          },
          sessionMetadata: { tenant: "tenant-secret" },
        }),
        buildMessage({
          id: "trace-message",
          category: "trace",
          text: "TRACE_PAYLOAD_SHOULD_NOT_RENDER",
        }),
      ],
    });

    const serialized = JSON.stringify(conversation);

    expect(serialized).toContain("Visible answer");
    expect(serialized).toContain("report.pdf");
    for (const forbidden of [
      "private chain of thought",
      "internal.example.invalid",
      "Traceback",
      "attachment-secret-id",
      "C:\\Users",
      "tenant-secret",
      "database password leaked",
      "TRACE_PAYLOAD_SHOULD_NOT_RENDER",
      "5f8b7d89-82af-4b3d-82ef-4f637f124888",
    ]) {
      expect(serialized).not.toContain(forbidden);
    }
  });

  it("omits rows without client-visible content and rejects malformed timestamps", () => {
    const conversation = normalizeInspectorConversation({
      activeSourceFlowId: "flow-1",
      activeSessionId: "session-a",
      resolvedSourceFlowId: "flow-1",
      resolvedSessionId: "session-a",
      messages: [
        buildMessage({
          id: "empty-tool",
          role: "assistant",
          text: '{"tool":"lookup","payload":{"secret":true}}',
          contentBlocks: [{ type: "tool", text: "tool payload" }],
          files: [],
        }),
        buildMessage({
          id: "bad-date",
          role: "user",
          text: "Visible without raw date",
          timestamp: "not-a-real-backend-date",
        }),
      ],
    });

    expect(conversation?.messages).toHaveLength(1);
    expect(conversation?.messages[0]).toEqual(
      expect.objectContaining({
        role: "user",
        body: ["Visible without raw date"],
      }),
    );
    expect(conversation?.messages[0]).not.toHaveProperty("timestamp");
    expect(JSON.stringify(conversation)).not.toContain(
      "not-a-real-backend-date",
    );
  });

  it("keeps messages stamped with the per-user virtual flow id", () => {
    // Persisted messages come back from /monitor/messages/shared under a virtual
    // flow id derived from (user, source flow), never the source flow id in the URL.
    // Accepting only the source id silently discarded the entire transcript, which
    // earlier fixtures hid by setting flowId equal to activeSourceFlowId.
    const conversation = normalizeInspectorConversation({
      activeSourceFlowId: "flow-1",
      activeSessionId: "session-a",
      resolvedSourceFlowId: "flow-1",
      resolvedSessionId: "session-a",
      virtualFlowId: "virtual-flow-9",
      messages: [
        buildMessage({
          id: "persisted",
          flowId: "virtual-flow-9",
          role: "user",
          text: "Persisted under the virtual flow id",
        }),
        buildMessage({
          id: "streamed",
          flowId: "flow-1",
          role: "assistant",
          text: "Streamed under the source flow id",
        }),
      ],
    });

    expect(conversation?.messages.map((message) => message.body[0])).toEqual([
      "Persisted under the virtual flow id",
      "Streamed under the source flow id",
    ]);
  });

  it("still rejects messages from an unrelated flow", () => {
    const conversation = normalizeInspectorConversation({
      activeSourceFlowId: "flow-1",
      activeSessionId: "session-a",
      resolvedSourceFlowId: "flow-1",
      resolvedSessionId: "session-a",
      virtualFlowId: "virtual-flow-9",
      messages: [
        buildMessage({
          flowId: "someone-elses-flow",
          role: "user",
          text: "SHOULD_NOT_RENDER",
        }),
      ],
    });

    expect(conversation?.messages).toEqual([]);
  });
});
