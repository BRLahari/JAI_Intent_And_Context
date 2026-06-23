import type {
  WorkspaceRunMessageListResponse,
  WorkspaceRunMessageRead,
} from "@/controllers/API/queries/workspace";
import {
  extractRenderableDelta,
  isRenderableConversationMessage,
  isSameUserPromptIdentity,
  normalizeWorkspaceStreamEnvelope,
  reconcileClientOnlyUserPromptMessages,
  reduceWorkspaceConversationStreamEvent,
} from "./workspaceConversationStreamReducer";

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
  it("extracts primitive string deltas without trimming renderable whitespace", () => {
    expect(extractRenderableDelta({ delta: "  hello world  " })).toBe(
      "  hello world  ",
    );
    expect(extractRenderableDelta({ chunk: "\n  next token" })).toBe(
      "\n  next token",
    );
  });

  it("rejects non-string delta fields instead of falling back to renderable text", () => {
    expect(
      extractRenderableDelta({
        delta: { text: "object text" },
        text: "fallback text",
      }),
    ).toBeUndefined();
    expect(
      extractRenderableDelta({ delta: ["array text"], text: "fallback text" }),
    ).toBeUndefined();
  });

  it.each([
    { delta: '{"text":"object text"}' },
    { delta: '["array text"]' },
    { delta: ' {"event":"message.delta","data":{"delta":"object text"}} ' },
  ])("rejects deltas that parse as JSON objects or arrays", (payload) => {
    expect(extractRenderableDelta(payload)).toBeUndefined();
  });

  it.each([
    { delta: '{title: "debug", contents: "object text"}' },
    { delta: "[{ tool: 'search', status: 'running' }]" },
    { delta: "{payload: {steps: []}}" },
  ])("rejects JSON-like deltas with control keys", (payload) => {
    expect(extractRenderableDelta(payload)).toBeUndefined();
  });

  it("stream parser ignores Agent Steps payloads", () => {
    const normalizedEvent = normalizeWorkspaceStreamEnvelope(
      buildEvent("message.delta", {
        message_id: "assistant-message-1",
        session_id: "session-1",
        delta: '{"title":"Agent Steps","contents":[{"tool":"search"}]}',
      }),
    );

    expect(normalizedEvent).toMatchObject({
      kind: "ignored",
      known: false,
      malformed: false,
      type: "message.delta",
    });
  });
  it("message.created upserts normalized conversation messages by id", () => {
    const currentMessages = buildMessageList([
      buildMessage({ id: "message-1", text: "Old text" }),
    ]);
    const replacement = buildMessage({
      id: "message-1",
      actor: "assistant",
      sessionId: "session-1",
      text: "Updated text",
      files: ["runtime/file.txt"],
    });

    const reduction = reduceWorkspaceConversationStreamEvent(
      currentMessages,
      buildEvent("message.created", { message: replacement }),
    );

    expect(reduction.messages?.items).toHaveLength(1);
    expect(reduction.messages?.items[0]).toMatchObject({
      id: "message-1",
      sessionId: "session-1",
      text: "Updated text",
      files: ["runtime/file.txt"],
    });
  });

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

  it("identifies natural text and safe errors as renderable, but rejects structured payloads", () => {
    expect(
      isRenderableConversationMessage(
        buildMessage({ actor: "assistant", text: "Here is your summary." }),
      ),
    ).toBe(true);
    expect(
      isRenderableConversationMessage(
        buildMessage({ actor: "user", text: "Run the report" }),
      ),
    ).toBe(true);
    expect(
      isRenderableConversationMessage(
        buildMessage({ error: true, category: "error", text: "Tool failed" }),
      ),
    ).toBe(true);
    expect(
      isRenderableConversationMessage(
        buildMessage({
          text: '{"title":"Agent Steps","contents":[{"tool":"search"}]}',
        }),
      ),
    ).toBe(false);
    expect(
      isRenderableConversationMessage(
        buildMessage({
          text: "",
          contentBlocks: [{ type: "agent_steps", title: "Agent Steps" }],
        }),
      ),
    ).toBe(false);
    expect(
      isRenderableConversationMessage(
        buildMessage({
          text: "Final answer after tool call.",
          contentBlocks: [{ type: "agent_steps", title: "Agent Steps" }],
        }),
      ),
    ).toBe(true);
  });

  it("does not render arbitrary JSON payloads as assistant text", () => {
    const currentMessages = buildMessageList([
      buildMessage({ id: "existing-message", text: "Existing" }),
    ]);
    const jsonMessage = buildMessage({
      id: "json-message",
      text: '{"foo":"bar","nested":{"value":true}}',
    });

    const reduction = reduceWorkspaceConversationStreamEvent(
      currentMessages,
      buildEvent("message.created", { message: jsonMessage }),
    );

    expect(reduction.known).toBe(false);
    expect(reduction.ignored).toBe(true);
    expect(reduction.messages).toBeUndefined();
  });

  it("skips message.created Agent Steps payloads instead of rendering JSON bubbles", () => {
    const currentMessages = buildMessageList([
      buildMessage({ id: "existing-message", text: "Existing" }),
    ]);
    const agentStepsMessage = buildMessage({
      id: "agent-steps-message",
      text: '{"title":"Agent Steps","contents":[{"tool":"search","status":"completed"}]}',
    });

    const reduction = reduceWorkspaceConversationStreamEvent(
      currentMessages,
      buildEvent("message.created", { message: agentStepsMessage }),
    );

    expect(reduction.known).toBe(false);
    expect(reduction.ignored).toBe(true);
    expect(reduction.messages).toBeUndefined();
  });

  it("appends streaming assistant partials after the user prompt", () => {
    const currentMessages = buildMessageList([
      buildMessage({
        id: "user-message-1",
        actor: "user",
        sender: "User",
        senderName: "User",
        text: "Summarize Q3 revenue",
        timestamp: "2026-06-10T20:49:46.403297Z",
      }),
    ]);

    const reduction = reduceWorkspaceConversationStreamEvent(
      currentMessages,
      buildEvent("message.delta", {
        message_id: "assistant-message-1",
        session_id: "session-1",
        delta: "Revenue improved",
        timestamp: "2026-06-10T20:49:46Z",
      }),
    );

    expect(reduction.messages?.items.map((message) => message.id)).toEqual([
      "user-message-1",
      "assistant-message-1",
    ]);
    expect(reduction.messages?.items[1]).toMatchObject({
      actor: "assistant",
      text: "Revenue improved",
      streaming: true,
      clientOnly: true,
    });
  });

  it("message.completed replaces an assistant partial without moving the user prompt", () => {
    const userMessage = buildMessage({
      id: "user-message-1",
      actor: "user",
      sender: "User",
      senderName: "User",
      text: "Summarize Q3 revenue",
      timestamp: "2026-06-10T20:49:46.403297Z",
    });
    const partialReduction = reduceWorkspaceConversationStreamEvent(
      buildMessageList([userMessage]),
      buildEvent("message.delta", {
        message_id: "assistant-message-1",
        session_id: "session-1",
        delta: "Revenue",
      }),
    );
    const completedMessage = buildMessage({
      id: "assistant-message-1",
      actor: "assistant",
      sender: "assistant",
      senderName: "assistant",
      text: "Revenue improved in Q3.",
      timestamp: "2026-06-10T20:49:46Z",
    });

    const completedReduction = reduceWorkspaceConversationStreamEvent(
      partialReduction.messages,
      buildEvent("message.completed", { message: completedMessage }),
    );

    expect(completedReduction.messages?.items).toEqual([
      userMessage,
      completedMessage,
    ]);
  });

  it("message.delta with a plain token string appends assistant text", () => {
    const firstReduction = reduceWorkspaceConversationStreamEvent(
      buildMessageList(),
      buildEvent("message.delta", {
        message_id: "assistant-message-1",
        session_id: "session-1",
        token: "Hello",
      }),
    );
    const secondReduction = reduceWorkspaceConversationStreamEvent(
      firstReduction.messages,
      buildEvent("message.delta", {
        message_id: "assistant-message-1",
        session_id: "session-1",
        token: " world",
      }),
    );

    expect(secondReduction.messages?.items).toHaveLength(1);
    expect(secondReduction.messages?.items[0]).toMatchObject({
      id: "assistant-message-1",
      text: "Hello world",
      streaming: true,
      clientOnly: true,
    });
  });

  it("appends string token chunks into one assistant partial bubble", () => {
    const reduction = reduceWorkspaceConversationStreamEvent(
      buildMessageList(),
      buildEvent("message.delta", {
        message_id: "assistant-message-1",
        session_id: "session-1",
        token: "Partial",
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

  it("appends multiple message.delta chunks to the same assistant partial message", () => {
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

  it("preserves whitespace-prefixed token chunks during assistant streaming", () => {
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
        delta: "\n  world",
      }),
    );

    expect(secondReduction.messages?.items[0]?.text).toBe("Hello\n  world");
  });

  it("does not create a partial assistant message for empty deltas", () => {
    const currentMessages = buildMessageList();

    const reduction = reduceWorkspaceConversationStreamEvent(
      currentMessages,
      buildEvent("message.delta", {
        message_id: "assistant-message-1",
        session_id: "session-1",
        delta: "   ",
      }),
    );

    expect(reduction.known).toBe(false);
    expect(reduction.ignored).toBe(true);
    expect(reduction.messages).toBeUndefined();
  });

  it.each([{ delta: { text: "object text" } }, { delta: ["array text"] }])(
    "does not render dict/list payloads as object text",
    (payload) => {
      const currentMessages = buildMessageList();

      const reduction = reduceWorkspaceConversationStreamEvent(
        currentMessages,
        buildEvent("message.delta", {
          message_id: "assistant-message-1",
          session_id: "session-1",
          ...payload,
        }),
      );

      expect(reduction.known).toBe(false);
      expect(reduction.ignored).toBe(true);
      expect(reduction.messages).toBeUndefined();
    },
  );

  it("ignores JSON-looking structured strings in message.delta payloads", () => {
    const currentMessages = buildMessageList();

    const reduction = reduceWorkspaceConversationStreamEvent(
      currentMessages,
      buildEvent("message.delta", {
        message_id: "assistant-message-1",
        session_id: "session-1",
        delta: '{"event":"message.delta","data":{"delta":"object text"}}',
      }),
    );

    expect(reduction.known).toBe(false);
    expect(reduction.ignored).toBe(true);
    expect(reduction.messages).toBeUndefined();
  });

  it("message.completed replaces a streaming partial instead of appending a JSON bubble", () => {
    const partialReduction = reduceWorkspaceConversationStreamEvent(
      buildMessageList(),
      buildEvent("message.delta", {
        messageId: "assistant-message-1",
        sessionId: "session-1",
        delta: "Partial answer",
      }),
    );
    const completedMessage = buildMessage({
      id: "assistant-message-1",
      text: "Final answer",
      timestamp: "2026-01-03T12:05:00Z",
    });

    const completedReduction = reduceWorkspaceConversationStreamEvent(
      partialReduction.messages,
      buildEvent("message.completed", { message: completedMessage }),
    );

    expect(completedReduction.messages?.items).toHaveLength(1);
    expect(completedReduction.messages?.items[0]).toEqual(completedMessage);
    expect(
      completedReduction.messages?.items.some((message) =>
        message.text.includes("{"),
      ),
    ).toBe(false);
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

  it("keeps ignoring raw Agent Steps JSON text on completion", () => {
    const partialReduction = reduceWorkspaceConversationStreamEvent(
      buildMessageList(),
      buildEvent("message.delta", {
        message_id: "assistant-message-1",
        session_id: "session-1",
        delta: "Thinking",
      }),
    );
    const agentStepsMessage = buildMessage({
      id: "assistant-message-1",
      text: '{"title":"Agent Steps","contents":[{"tool":"search","status":"completed"}]}',
    });

    const completedReduction = reduceWorkspaceConversationStreamEvent(
      partialReduction.messages,
      buildEvent("message.completed", { message: agentStepsMessage }),
    );

    expect(completedReduction.known).toBe(false);
    expect(completedReduction.ignored).toBe(true);
    expect(completedReduction.messages).toBeUndefined();
  });

  it("skips empty message.completed typed Agent Steps content blocks", () => {
    const currentMessages = buildMessageList([
      buildMessage({ id: "existing-message", text: "Existing" }),
    ]);
    const agentStepsMessage = buildMessage({
      id: "agent-steps-message",
      text: "",
      contentBlocks: [{ type: "agent_steps", title: "Agent Steps" }],
    });

    const reduction = reduceWorkspaceConversationStreamEvent(
      currentMessages,
      buildEvent("message.completed", { message: agentStepsMessage }),
    );

    expect(reduction.known).toBe(false);
    expect(reduction.ignored).toBe(true);
    expect(reduction.messages).toBeUndefined();
  });

  it("renders final assistant answer with typed Agent Steps content blocks", () => {
    const currentMessages = buildMessageList([
      buildMessage({ id: "existing-message", text: "Existing" }),
    ]);
    const agentAnswerMessage = buildMessage({
      id: "agent-answer-message",
      text: "The lookup found ORCHID-731.",
      contentBlocks: [{ type: "agent_steps", title: "Agent Steps" }],
    });

    const reduction = reduceWorkspaceConversationStreamEvent(
      currentMessages,
      buildEvent("message.completed", { message: agentAnswerMessage }),
    );

    expect(reduction.known).toBe(true);
    expect(reduction.messages?.items).toContainEqual(agentAnswerMessage);
  });

  it("does not append duplicate user prompts by same normalized role, session, and text", () => {
    const currentMessages = buildMessageList([
      buildMessage({
        id: "user-message-1",
        actor: "user",
        sender: "User",
        senderName: "User",
        text: "Run the report",
      }),
    ]);
    const duplicatePrompt = buildMessage({
      id: "user-message-2",
      actor: "human",
      sender: "Human",
      senderName: "Human",
      text: "  Run the report  ",
    });

    const reduction = reduceWorkspaceConversationStreamEvent(
      currentMessages,
      buildEvent("message.created", { message: duplicatePrompt }),
    );

    expect(reduction.messages).toBe(currentMessages);
    expect(reduction.messages?.items).toHaveLength(1);
    expect(reduction.messages?.items[0]?.id).toBe("user-message-1");
  });

  it("replaces a matching client-only optimistic user prompt with the server message", () => {
    const optimisticPrompt = buildMessage({
      id: "client-user-message-1",
      actor: "user",
      sender: "You",
      senderName: "You",
      text: "Run   the\nreport",
      timestamp: "2026-01-03T12:03:59Z",
      clientOnly: true,
      sessionMetadata: {
        runId: "run-1",
        clientCorrelationId: "client-prompt-1",
      },
    });
    const serverPrompt = buildMessage({
      id: "server-user-message-1",
      actor: "human",
      sender: "Human",
      senderName: "Human",
      text: "  Run the report  ",
      timestamp: "2026-01-03T12:04:01Z",
      sessionMetadata: { clientCorrelationId: "client-prompt-1" },
    });

    const reduction = reduceWorkspaceConversationStreamEvent(
      buildMessageList([optimisticPrompt]),
      buildEvent("message.created", { message: serverPrompt }),
    );

    expect(reduction.messages?.items).toHaveLength(1);
    expect(reduction.messages?.items[0]).toEqual(serverPrompt);
    expect(reduction.messages?.items[0]).not.toHaveProperty("clientOnly");
  });

  it("replaces fetched client-only optimistic prompts with matching persisted server prompts", () => {
    const optimisticPrompt = buildMessage({
      id: "client-user-message-1",
      actor: "user",
      sender: "You",
      senderName: "You",
      text: "Run   the\nreport",
      timestamp: "2026-01-03T12:03:59Z",
      clientOnly: true,
      files: ["optimistic-file"],
      contentBlocks: [{ type: "optimistic" }],
      sessionMetadata: {
        runId: "run-1",
        clientCorrelationId: "client-prompt-1",
      },
    });
    const serverPrompt = buildMessage({
      id: "server-user-message-1",
      actor: "human",
      sender: "Human",
      senderName: "Human",
      text: "  Run the report  ",
      timestamp: "2026-01-03T12:04:01Z",
      files: ["server-file"],
      contentBlocks: [{ type: "server" }],
      sessionMetadata: {
        runId: "run-1",
        clientCorrelationId: "client-prompt-1",
        persisted: true,
      },
    });
    const assistantMessage = buildMessage({
      id: "assistant-message-1",
      text: "Done",
    });

    const reconciledMessages = reconcileClientOnlyUserPromptMessages(
      buildMessageList([optimisticPrompt, serverPrompt, assistantMessage]),
      { runId: "run-1" },
    );

    expect(reconciledMessages.items).toEqual([serverPrompt, assistantMessage]);
    expect(reconciledMessages.items[0]).toMatchObject({
      id: "server-user-message-1",
      timestamp: "2026-01-03T12:04:01Z",
      sender: "Human",
      senderName: "Human",
      files: ["server-file"],
      contentBlocks: [{ type: "server" }],
      sessionMetadata: {
        runId: "run-1",
        clientCorrelationId: "client-prompt-1",
        persisted: true,
      },
    });
    expect(reconciledMessages.items[0]).not.toHaveProperty("clientOnly");
  });

  it("keeps client-only optimistic prompts when prompt identity metadata conflicts", () => {
    const optimisticPrompt = buildMessage({
      id: "client-user-message-1",
      actor: "user",
      sender: "You",
      senderName: "You",
      text: "Run the report",
      clientOnly: true,
      sessionMetadata: { runId: "run-other" },
    });
    const serverPrompt = buildMessage({
      id: "server-user-message-1",
      actor: "user",
      sender: "User",
      senderName: "User",
      text: "Run the report",
    });

    const reduction = reduceWorkspaceConversationStreamEvent(
      buildMessageList([optimisticPrompt]),
      buildEvent("message.created", { message: serverPrompt }),
    );

    expect(reduction.messages?.items).toHaveLength(2);
    expect(reduction.messages?.items.map((message) => message.id)).toEqual([
      "client-user-message-1",
      "server-user-message-1",
    ]);
  });

  it("matches user prompt identities by run, session, role alias, text, timestamp, and correlation id", () => {
    expect(
      isSameUserPromptIdentity(
        buildMessage({
          actor: null,
          sender: "You",
          senderName: "You",
          text: "Summarize   this\nthread",
          sessionMetadata: {
            run_id: "run-1",
            client_message_id: "client-1",
          },
        }),
        buildMessage({
          id: "server-user-message-1",
          actor: "human",
          sender: "Human",
          senderName: "Human",
          text: "  Summarize this thread ",
          timestamp: "2026-01-03T12:04:30Z",
        }),
        {
          payload: {
            runId: "run-1",
            clientMessageId: "client-1",
          },
        },
      ),
    ).toBe(true);
  });

  it("treats authenticated display names and user aliases as the same prompt author", () => {
    expect(
      isSameUserPromptIdentity(
        buildMessage({
          actor: null,
          sender: "Ava Workspace",
          senderName: "Ava Workspace",
          text: "Summarize this thread",
          sessionMetadata: { run_id: "run-1" },
        }),
        buildMessage({
          id: "server-user-message-1",
          actor: "human",
          sender: "Human",
          senderName: "Human",
          text: "Summarize this thread",
          timestamp: "2026-01-03T12:03:30Z",
        }),
        { runId: "run-1" },
      ),
    ).toBe(true);
  });

  it("matches authenticated display-name prompts when role aliases are missing", () => {
    expect(
      isSameUserPromptIdentity(
        buildMessage({
          actor: null,
          sender: "Ava Workspace",
          senderName: "Ava Workspace",
          text: "Run the report",
          timestamp: "2026-01-03T12:03:00Z",
        }),
        buildMessage({
          id: "server-user-message-1",
          actor: null,
          sender: "Ava Workspace",
          senderName: "Ava Workspace",
          text: "Run the report",
          timestamp: "2026-01-03T12:03:30Z",
        }),
      ),
    ).toBe(true);
  });

  it("does not match user prompt identities outside the timestamp tolerance", () => {
    expect(
      isSameUserPromptIdentity(
        buildMessage({
          actor: "user",
          sender: "You",
          senderName: "You",
          text: "Run the report",
          timestamp: "2026-01-03T12:03:00Z",
        }),
        buildMessage({
          id: "server-user-message-1",
          actor: "user",
          sender: "User",
          senderName: "User",
          text: "Run the report",
          timestamp: "2026-01-03T12:10:00Z",
        }),
      ),
    ).toBe(false);
  });

  it("does not apply user-prompt dedupe to message.completed events", () => {
    const currentMessages = buildMessageList([
      buildMessage({
        id: "user-message-1",
        actor: "user",
        sender: "User",
        senderName: "User",
        text: "Run the report",
      }),
    ]);
    const completedUserPrompt = buildMessage({
      id: "user-message-2",
      actor: "human",
      sender: "Human",
      senderName: "Human",
      text: "Run the report",
    });

    const reduction = reduceWorkspaceConversationStreamEvent(
      currentMessages,
      buildEvent("message.completed", { message: completedUserPrompt }),
    );

    expect(reduction.messages?.items).toHaveLength(2);
    expect(reduction.messages?.items.map((message) => message.id)).toEqual([
      "user-message-1",
      "user-message-2",
    ]);
  });

  it("keeps identical assistant replies when they have different message ids", () => {
    const currentMessages = buildMessageList([
      buildMessage({ id: "assistant-message-1", text: "Same reply" }),
    ]);
    const secondAssistantReply = buildMessage({
      id: "assistant-message-2",
      text: "Same reply",
    });

    const reduction = reduceWorkspaceConversationStreamEvent(
      currentMessages,
      buildEvent("message.created", { message: secondAssistantReply }),
    );

    expect(reduction.messages?.items).toHaveLength(2);
    expect(reduction.messages?.items.map((message) => message.id)).toEqual([
      "assistant-message-1",
      "assistant-message-2",
    ]);
  });

  it("message.removed deletes the matching message from the conversation cache", () => {
    const currentMessages = buildMessageList([
      buildMessage({ id: "message-1", text: "Keep" }),
      buildMessage({ id: "message-2", text: "Remove" }),
    ]);

    const reduction = reduceWorkspaceConversationStreamEvent(
      currentMessages,
      buildEvent("message.removed", { message_id: "message-2" }),
    );

    expect(reduction.messages?.items.map((message) => message.id)).toEqual([
      "message-1",
    ]);
  });

  it("workspace.error does not render raw debug payloads as assistant text", () => {
    const reduction = reduceWorkspaceConversationStreamEvent(
      buildMessageList(),
      buildEvent("workspace.error", {
        id: "workspace-error-debug",
        session_id: "session-1",
        error: '{"debug":true,"trace":"internal","data":{"secret":"x"}}',
      }),
    );

    expect(reduction.messages?.items).toHaveLength(1);
    expect(reduction.messages?.items[0]).toMatchObject({
      id: "workspace-error-debug",
      actor: "assistant",
      error: true,
      text: "Workspace run stream failed.",
    });
    expect(reduction.messages?.items[0]?.text).not.toContain("debug");
    expect(reduction.messages?.items[0]?.text).not.toContain("secret");
  });

  it("workspace.error renders only safe user-visible error text", () => {
    const unsafeReduction = reduceWorkspaceConversationStreamEvent(
      buildMessageList(),
      buildEvent("workspace.error", {
        id: "workspace-error-run-1",
        session_id: "session-1",
        error: '{"trace":"internal stack","debug":true}',
      }),
    );
    const safeReduction = reduceWorkspaceConversationStreamEvent(
      buildMessageList(),
      buildEvent("workspace.error", {
        id: "workspace-error-run-2",
        session_id: "session-1",
        error: "Tool failed safely",
        detail: '{"trace":"do not expose"}',
      }),
    );

    expect(unsafeReduction.error).toBe("Workspace run stream failed.");
    expect(unsafeReduction.messages?.items[0]?.text).toBe(
      "Workspace run stream failed.",
    );
    expect(unsafeReduction.messages?.items[0]?.text).not.toContain("{");
    expect(safeReduction.error).toBe("Tool failed safely");
    expect(safeReduction.messages?.items[0]?.text).toBe("Tool failed safely");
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

  it("ignores unknown stream events without changing messages", () => {
    const currentMessages = buildMessageList([buildMessage()]);

    const reduction = reduceWorkspaceConversationStreamEvent(currentMessages, {
      type: "unknown.event",
      data: JSON.stringify({ event: "unknown.event" }),
    });

    expect(reduction.known).toBe(false);
    expect(reduction.messages).toBeUndefined();
  });

  it("normalizes renderable conversation events into discriminated payloads", () => {
    const message = buildMessage({ id: "message-2", text: "Created" });

    expect(
      normalizeWorkspaceStreamEnvelope(
        buildEvent("message.created", { message }),
      ),
    ).toMatchObject({
      kind: "message.created",
      known: true,
      malformed: false,
      message,
    });

    expect(
      normalizeWorkspaceStreamEnvelope(
        buildEvent("message.delta", {
          message_id: "assistant-message-1",
          delta: " token",
        }),
      ),
    ).toMatchObject({
      kind: "message.delta",
      known: true,
      malformed: false,
      messageId: "assistant-message-1",
      delta: " token",
    });
  });

  it("normalizes JSON control payloads as unknown ignored events", () => {
    const normalizedEvent = normalizeWorkspaceStreamEnvelope(
      buildEvent("message.delta", {
        message_id: "assistant-message-1",
        delta: '{"title":"Agent Steps","contents":[{"tool":"search"}]}',
      }),
    );

    expect(normalizedEvent).toMatchObject({
      kind: "ignored",
      known: false,
      malformed: false,
      type: "message.delta",
    });
  });

  it("ignores malformed stream event payloads without changing messages", () => {
    const currentMessages = buildMessageList([buildMessage()]);

    const reduction = reduceWorkspaceConversationStreamEvent(currentMessages, {
      type: "message.created",
      data: "{not-json",
    });

    expect(reduction.malformed).toBe(true);
    expect(reduction.messages).toBeUndefined();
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
