import {
  getConversationMessageBody,
  getSafeConversationText,
  isRenderableConversationMessage,
  normalizeConversationMessage,
  normalizeConversationRole,
} from "./normalizeConversationMessage";

describe("normalizeConversationMessage", () => {
  it("accepts legacy MessageTable-style snake_case and camelCase records", () => {
    expect(
      normalizeConversationMessage({
        id: "message-1",
        flow_id: "flow-1",
        sessionId: "session-1",
        runId: "run-1",
        sender: "human",
        sender_name: "Pat",
        text: "Hello",
        files: ["/tmp/report.pdf"],
        content_blocks: [{ type: "text", text: "Block text" }],
        timestamp: "2026-06-16T12:00:00Z",
        properties: { source: "test" },
        session_metadata: { pinned: true },
        error: false,
        edit: true,
        category: "chat",
      }),
    ).toEqual({
      id: "message-1",
      flowId: "flow-1",
      sessionId: "session-1",
      runId: "run-1",
      role: "user",
      senderName: "Pat",
      text: "Hello",
      files: [{ filePath: "/tmp/report.pdf", name: "report.pdf" }],
      contentBlocks: [{ type: "text", text: "Block text" }],
      timestamp: "2026-06-16T12:00:00Z",
      error: false,
      edit: true,
      category: "chat",
      properties: { source: "test" },
      sessionMetadata: { pinned: true },
    });
  });

  it.each([
    ["user", "user"],
    ["human", "user"],
    ["you", "user"],
    ["machine", "assistant"],
    ["ai", "assistant"],
    ["assistant", "assistant"],
    ["bot", "assistant"],
    ["agent", "assistant"],
    ["tool", "tool"],
    ["function", "tool"],
    ["system", "system"],
    ["reviewer", "unknown"],
  ] as const)("normalizes %s role to %s", (sender, role) => {
    expect(normalizeConversationRole({ sender })).toBe(role);
  });

  it("suppresses JSON object/array and JSON-like control payload text", () => {
    expect(
      getSafeConversationText('{"event":"trace","data":[]}'),
    ).toBeUndefined();
    expect(getSafeConversationText('[{"status":"running"}]')).toBeUndefined();
    expect(getSafeConversationText("{event: trace, data: []}")).toBeUndefined();
    expect(getSafeConversationText("Use {braces} in the answer")).toBe(
      "Use {braces} in the answer",
    );
  });

  it("falls back to renderable content block text when text is not safe", () => {
    const normalized = normalizeConversationMessage({
      id: "message-1",
      session_id: "session-1",
      sender: "assistant",
      text: '{"payload": {}}',
      contentBlocks: [
        { type: "trace", text: "hidden" },
        { type: "plain_text", content: "Visible block" },
      ],
    });

    expect(getConversationMessageBody(normalized)).toEqual(["Visible block"]);
  });

  it("filters non-renderable categories and roles", () => {
    expect(
      isRenderableConversationMessage(
        normalizeConversationMessage({
          id: "message-1",
          session_id: "session-1",
          sender: "assistant",
          text: "Trace payload",
          category: "trace",
        }),
      ),
    ).toBe(false);
    expect(
      isRenderableConversationMessage(
        normalizeConversationMessage({
          id: "message-2",
          session_id: "session-1",
          sender: "debug",
          text: "Debug payload",
        }),
      ),
    ).toBe(false);
  });


  it.each([
    ["SMOKE_POLICY_ALLOWED: access granted\nCompany data used: no."],
    ["SMOKE_POLICY_ALLOWED: access granted\nCompany data used: yes."],
    ["SMOKE_POLICY_DENIED: blocked\nCompany data used: no."],
  ])("keeps canonical workspace assistant policy text renderable", (text) => {
    expect(getSafeConversationText(text)).toBe(text);
    expect(
      isRenderableConversationMessage(
        normalizeConversationMessage({
          id: "workspace-policy-message",
          session_id: "session-1",
          sender: "assistant",
          text,
          category: "message",
        }),
      ),
    ).toBe(true);
  });

  it("continues to hide raw workspace tool-result JSON wrappers", () => {
    expect(
      getSafeConversationText(
        '{"ok":true,"message":"SMOKE_POLICY_ALLOWED: access granted","evidence_scheduled":false}',
      ),
    ).toBeUndefined();
  });

  it("keeps streaming empty assistant messages renderable", () => {
    expect(
      isRenderableConversationMessage(
        normalizeConversationMessage({
          id: "message-1",
          session_id: "session-1",
          sender: "assistant",
          text: "   ",
          streaming: true,
        }),
      ),
    ).toBe(true);
  });
});
