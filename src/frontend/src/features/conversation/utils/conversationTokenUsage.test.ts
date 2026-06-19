import type { ConversationMessage } from "../contracts/conversationTypes";
import { summarizeConversationTokenUsage } from "./conversationTokenUsage";

const message = (
  overrides: Partial<ConversationMessage> & Record<string, unknown>,
): ConversationMessage =>
  ({
    id: "message-id",
    sessionId: "session-a",
    role: "assistant",
    senderName: "AI",
    text: "Hello",
    files: [],
    contentBlocks: [],
    ...overrides,
  }) as ConversationMessage;

describe("summarizeConversationTokenUsage", () => {
  it("sums total_tokens across AI messages in one session", () => {
    const summary = summarizeConversationTokenUsage(
      [
        message({ id: "1", properties: { usage: { total_tokens: 10 } } }),
        message({ id: "2", properties: { usage: { total_tokens: 15 } } }),
      ],
      "session-a",
    );

    expect(summary).toEqual({
      inputTokens: 0,
      outputTokens: 0,
      totalTokens: 25,
      messageCount: 2,
      hasUsage: true,
    });
  });

  it("isolates usage by selected session", () => {
    const summary = summarizeConversationTokenUsage(
      [
        message({ id: "1", sessionId: "session-a", properties: { usage: { total_tokens: 10 } } }),
        message({ id: "2", sessionId: "session-b", properties: { usage: { total_tokens: 99 } } }),
      ],
      "session-b",
    );

    expect(summary.totalTokens).toBe(99);
    expect(summary.messageCount).toBe(1);
  });

  it("falls back to input_tokens plus output_tokens when total_tokens is missing", () => {
    const summary = summarizeConversationTokenUsage(
      [message({ properties: { usage: { input_tokens: 3, output_tokens: 7 } } })],
      "session-a",
    );

    expect(summary.inputTokens).toBe(3);
    expect(summary.outputTokens).toBe(7);
    expect(summary.totalTokens).toBe(10);
  });

  it("supports camelCase and alternate prompt/completion token keys", () => {
    const summary = summarizeConversationTokenUsage(
      [
        message({ properties: { usage: { inputTokens: 4, outputTokens: 5 } } }),
        message({
          id: "2",
          role: "unknown",
          senderName: "bot",
          properties: { usage: { promptTokens: 6, completionTokens: 7, totalTokens: 20 } },
        }),
      ],
      "session-a",
    );

    expect(summary.inputTokens).toBe(10);
    expect(summary.outputTokens).toBe(12);
    expect(summary.totalTokens).toBe(29);
    expect(summary.messageCount).toBe(2);
  });

  it("ignores user messages even when they include usage", () => {
    const summary = summarizeConversationTokenUsage(
      [
        message({ role: "user", senderName: "User", properties: { usage: { total_tokens: 100 } } }),
        message({ id: "2", properties: { usage: { total_tokens: 8 } } }),
      ],
      "session-a",
    );

    expect(summary.totalTokens).toBe(8);
    expect(summary.messageCount).toBe(1);
  });

  it("ignores malformed usage without throwing", () => {
    expect(() =>
      summarizeConversationTokenUsage(
        [
          message({ properties: { usage: "invalid" } }),
          message({ id: "2", properties: { usage: { total_tokens: -1 } } }),
          message({ id: "3", streaming: true }),
        ],
        "session-a",
      ),
    ).not.toThrow();

    expect(
      summarizeConversationTokenUsage(
        [message({ properties: { usage: "invalid" } })],
        "session-a",
      ),
    ).toEqual({
      inputTokens: 0,
      outputTokens: 0,
      totalTokens: 0,
      messageCount: 0,
      hasUsage: false,
    });
  });

  it("deduplicates child flow usage when parent aggregate message is present in same user turn", () => {
    const summary = summarizeConversationTokenUsage(
      [
        message({ id: "user-1", role: "user", senderName: "User" }),
        message({ id: "child", properties: { usage: { total_tokens: 20 } } }),
        message({
          id: "parent",
          properties: { usage: { total_tokens: 35 }, usage_includes_tool_usage: true },
        }),
      ],
      "session-a",
    );

    expect(summary.totalTokens).toBe(35);
    expect(summary.messageCount).toBe(1);
  });

  it("counts child assistant usage when no parent aggregate exists", () => {
    const summary = summarizeConversationTokenUsage(
      [
        message({ id: "user-1", role: "user", senderName: "User" }),
        message({ id: "child", properties: { usage: { total_tokens: 20 } } }),
      ],
      "session-a",
    );

    expect(summary.totalTokens).toBe(20);
    expect(summary.messageCount).toBe(1);
  });

  it("deduplicates using Agent Steps fallback", () => {
    const summary = summarizeConversationTokenUsage(
      [
        message({ id: "user-1", role: "user", senderName: "User" }),
        message({ id: "child", properties: { usage: { total_tokens: 20 } } }),
        message({
          id: "parent",
          contentBlocks: [{ title: " Agent Steps ", contents: [] }],
          properties: { usage: { total_tokens: 35 } },
        }),
      ],
      "session-a",
    );

    expect(summary.totalTokens).toBe(35);
    expect(summary.messageCount).toBe(1);
  });

  it("does not dedupe across user turns", () => {
    const summary = summarizeConversationTokenUsage(
      [
        message({ id: "user-a", role: "user", senderName: "User" }),
        message({ id: "child", properties: { usage: { total_tokens: 20 } } }),
        message({
          id: "parent",
          properties: { usage: { total_tokens: 35 }, usage_includes_tool_usage: true },
        }),
        message({ id: "user-b", role: "user", senderName: "User" }),
        message({ id: "normal", properties: { usage: { total_tokens: 5 } } }),
      ],
      "session-a",
    );

    expect(summary.totalTokens).toBe(40);
    expect(summary.messageCount).toBe(2);
  });

  it("deduplicates only within the selected session", () => {
    const summary = summarizeConversationTokenUsage(
      [
        message({ id: "user-a", sessionId: "session-a", role: "user", senderName: "User" }),
        message({ id: "child-a", sessionId: "session-a", properties: { usage: { total_tokens: 20 } } }),
        message({
          id: "parent-a",
          sessionId: "session-a",
          properties: { usage: { total_tokens: 35 }, usage_includes_tool_usage: true },
        }),
        message({ id: "user-b", sessionId: "session-b", role: "user", senderName: "User" }),
        message({ id: "child-b", sessionId: "session-b", properties: { usage: { total_tokens: 99 } } }),
      ],
      "session-a",
    );

    expect(summary.totalTokens).toBe(35);
    expect(summary.messageCount).toBe(1);
  });

});
