import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";

import type { WorkspaceRunMessageRead } from "@/controllers/API/queries/workspace/use-get-run-messages";
import { WorkspaceConversationThread as ConversationThread } from "@/features/agent-workspace/components/WorkspaceConversationThread";
import { WorkspacePromptInput } from "@/features/agent-workspace/components/WorkspacePromptInput";
import { TEST_AGENT_WORKSPACE_RUN } from "../__fixtures__/agentWorkspaceRunFixtures";
import { StepListCard } from "../components/StepListCard";
import { ToolChoiceCard } from "../components/ToolChoiceCard";
import { workspaceDarkTheme } from "../theme";

const mockUploadWorkspaceRunAttachment = jest.fn();
const mockUseGetWorkspaceEvidenceScopes = jest.fn();
let mockIsAttachmentUploadPending = false;
const WORKSPACE_UUID_SCOPE_ID = "123e4567-e89b-42d3-a456-426614174000";

jest.mock(
  "@/controllers/API/queries/workspace/use-post-run-attachment",
  () => ({
    usePostWorkspaceRunAttachment: () => ({
      mutate: mockUploadWorkspaceRunAttachment,
      isPending: mockIsAttachmentUploadPending,
    }),
  }),
);

jest.mock(
  "@/controllers/API/queries/workspace/use-get-evidence-scopes",
  () => ({
    useGetWorkspaceEvidenceScopes: (...args: unknown[]) =>
      mockUseGetWorkspaceEvidenceScopes(...args),
  }),
);

const createMessage = (
  overrides: Partial<WorkspaceRunMessageRead>,
): WorkspaceRunMessageRead => ({
  id: "message-1",
  sessionId: "session-1",
  timestamp: "2026-01-03T12:03:00Z",
  actor: "user",
  sender: "user",
  senderName: "You",
  text: "Hello",
  files: [],
  error: false,
  edit: false,
  category: "message",
  contentBlocks: [],
  ...overrides,
});

const getEvidenceScopeTrigger = () => {
  const trigger = screen
    .getAllByRole("button")
    .find((button) => button.textContent?.includes("⊞"));

  if (!trigger) {
    throw new Error("Evidence scope trigger not found");
  }

  return trigger;
};

const getExpectedLocalTimestamp = (timestamp: string) => {
  const parsedTimestamp = new Date(timestamp);
  const pad = (value: number) => String(value).padStart(2, "0");

  return `${parsedTimestamp.getFullYear()}-${pad(
    parsedTimestamp.getMonth() + 1,
  )}-${pad(parsedTimestamp.getDate())} ${pad(parsedTimestamp.getHours())}:${pad(
    parsedTimestamp.getMinutes(),
  )}:${pad(parsedTimestamp.getSeconds())}`;
};

describe("ConversationThread", () => {
  it("renders user messages from message hook data", () => {
    render(
      <ConversationThread
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[
          createMessage({
            id: "user-message",
            senderName: "Workspace user",
            text: "Break down Q3 revenue.",
            category: "message",
          }),
        ]}
      />,
    );

    expect(screen.getByText("User")).toBeInTheDocument();
    expect(screen.queryByText("Workspace user")).not.toBeInTheDocument();
    expect(screen.getAllByText("Break down Q3 revenue.")).toHaveLength(1);
    expect(screen.getByText("message")).toBeInTheDocument();
    expect(screen.getByText("PM")).toBeInTheDocument();
    expect(screen.getAllByTestId("workspace-message")).toHaveLength(1);
  });

  it("renders assistant messages from message hook data", () => {
    render(
      <ConversationThread
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[
          createMessage({
            id: "assistant-message",
            actor: "assistant",
            sender: "assistant",
            senderName: "Revenue assistant",
            timestamp: "2026-01-03T12:04:00Z",
            text: "Here is the answer.",
            category: "answer",
          }),
        ]}
      />,
    );

    expect(screen.getByText("Revenue assistant")).toBeInTheDocument();
    expect(screen.getByText("Here is the answer.")).toBeInTheDocument();
    expect(screen.getByText("answer")).toBeInTheDocument();
    expect(screen.getByText("AI")).toBeInTheDocument();
  });

  it("renders conversation messages in the provided API order", () => {
    render(
      <ConversationThread
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[
          createMessage({
            id: "user-message",
            actor: "user",
            sender: "user",
            senderName: "You",
            timestamp: "2026-06-10T20:49:46.403297Z",
            text: "What changed in Q3 revenue?",
          }),
          createMessage({
            id: "assistant-message",
            actor: "assistant",
            sender: "assistant",
            senderName: "Revenue assistant",
            timestamp: "2026-06-10T20:49:46Z",
            text: "Q3 revenue increased because renewals improved.",
          }),
        ]}
      />,
    );

    expect(
      screen
        .getAllByTestId("workspace-message")
        .map((message) => message.textContent),
    ).toEqual([
      expect.stringContaining("What changed in Q3 revenue?"),
      expect.stringContaining(
        "Q3 revenue increased because renewals improved.",
      ),
    ]);
  });

  it("keeps a same-second user prompt before the assistant response despite timestamp precision differences", () => {
    render(
      <ConversationThread
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[
          createMessage({
            id: "same-turn-user",
            actor: "user",
            sender: "user",
            senderName: "You",
            timestamp: "2026-06-10T20:49:46.403297Z",
            text: "Explain the churn variance.",
          }),
          createMessage({
            id: "same-turn-assistant",
            actor: "assistant",
            sender: "assistant",
            senderName: "Revenue assistant",
            timestamp: "2026-06-10T20:49:46Z",
            text: "Churn variance came from enterprise downgrades.",
          }),
        ]}
      />,
    );

    const renderedMessages = screen
      .getAllByTestId("workspace-message")
      .map((message) => message.textContent ?? "");

    expect(renderedMessages[0]).toContain("Explain the churn variance.");
    expect(renderedMessages[1]).toContain(
      "Churn variance came from enterprise downgrades.",
    );
  });

  it("renders a streaming assistant badge and waiting state before the first token", () => {
    render(
      <ConversationThread
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[
          createMessage({
            id: "streaming-assistant-message",
            actor: "assistant",
            sender: "assistant",
            senderName: "Revenue assistant",
            timestamp: "2026-01-03T12:04:00Z",
            text: "",
            streaming: true,
          }),
        ]}
      />,
    );

    expect(screen.getByText("Streaming…")).toBeInTheDocument();
    expect(
      screen.getByTestId("workspace-message-streaming"),
    ).toBeInTheDocument();
    expect(screen.getByText("Waiting for response…")).toBeInTheDocument();
    expect(
      screen.getByTestId("workspace-message-streaming-waiting"),
    ).toBeInTheDocument();
    expect(screen.queryByText("No message content.")).not.toBeInTheDocument();
  });

  it("updates one streaming assistant bubble across multiple token deltas", () => {
    const baseStreamingMessage = createMessage({
      id: "streaming-assistant-message",
      actor: "assistant",
      sender: "assistant",
      senderName: "Revenue assistant",
      timestamp: "2026-01-03T12:04:00Z",
      text: "",
      streaming: true,
      clientOnly: true,
    });

    const { rerender } = render(
      <ConversationThread
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[baseStreamingMessage]}
      />,
    );

    rerender(
      <ConversationThread
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[{ ...baseStreamingMessage, text: "Hello" }]}
      />,
    );

    expect(screen.getAllByTestId("workspace-message")).toHaveLength(1);
    expect(screen.getByText("Hello")).toBeInTheDocument();

    rerender(
      <ConversationThread
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[{ ...baseStreamingMessage, text: "Hello world" }]}
      />,
    );

    expect(screen.getAllByTestId("workspace-message")).toHaveLength(1);
    expect(screen.getByText("Hello world")).toBeInTheDocument();
    expect(screen.queryByText("Hello")).not.toBeInTheDocument();
    expect(screen.getByText("Streaming…")).toBeInTheDocument();
  });

  it("omits tool messages from the central conversation", () => {
    render(
      <ConversationThread
        run={{ ...TEST_AGENT_WORKSPACE_RUN, plan: [], toolChoices: [] }}
        theme={workspaceDarkTheme}
        messages={[
          createMessage({
            id: "tool-message",
            actor: "tool",
            sender: "tool",
            senderName: "snowflake.run_sql",
            timestamp: "2026-01-03T12:05:00Z",
            text: "Returned 42 rows.",
            category: "tool",
          }),
        ]}
      />,
    );

    expect(screen.queryByText("snowflake.run_sql")).not.toBeInTheDocument();
    expect(screen.queryByText("Returned 42 rows.")).not.toBeInTheDocument();
    expect(screen.queryByText("tool")).not.toBeInTheDocument();
    expect(screen.queryByText("TL")).not.toBeInTheDocument();
    expect(screen.getByText("No messages yet")).toBeInTheDocument();
  });

  it("filters Agent Steps JSON and tool/debug payloads from central conversation text", () => {
    render(
      <ConversationThread
        run={{ ...TEST_AGENT_WORKSPACE_RUN, plan: [], toolChoices: [] }}
        theme={workspaceDarkTheme}
        messages={[
          createMessage({
            id: "user-message",
            actor: "user",
            sender: "user",
            senderName: "You",
            timestamp: "2026-01-03T12:03:00Z",
            text: "Please summarize revenue risk.",
          }),
          createMessage({
            id: "agent-steps-json",
            actor: "assistant",
            sender: "assistant",
            senderName: "Revenue assistant",
            timestamp: "2026-01-03T12:04:00Z",
            text: '{"title":"Agent Steps","contents":[{"tool":"search","status":"completed"}]}',
          }),
          createMessage({
            id: "tool-json",
            actor: "tool",
            sender: "tool",
            senderName: "snowflake.run_sql",
            timestamp: "2026-01-03T12:05:00Z",
            text: '{"tool":"snowflake.run_sql","data":{"rows":42}}',
            category: "tool",
          }),
          createMessage({
            id: "debug-payload",
            actor: "assistant",
            sender: "debug",
            senderName: "debug",
            timestamp: "2026-01-03T12:06:00Z",
            text: "Trace payload should not be central conversation copy",
            category: "debug",
          }),
          createMessage({
            id: "debug-event-json",
            actor: "assistant",
            sender: "assistant",
            senderName: "Revenue assistant",
            timestamp: "2026-01-03T12:06:30Z",
            text: '{"event":"debug","payload":{"trace":"control event"}}',
          }),
          createMessage({
            id: "assistant-message",
            actor: "assistant",
            sender: "assistant",
            senderName: "Revenue assistant",
            timestamp: "2026-01-03T12:07:00Z",
            text: "Revenue risk is concentrated in enterprise renewals.",
            category: "answer",
          }),
        ]}
      />,
    );

    const conversation = screen.getByTestId("conversation-centered-column");

    expect(conversation).toHaveTextContent("Please summarize revenue risk.");
    expect(conversation).toHaveTextContent(
      "Revenue risk is concentrated in enterprise renewals.",
    );
    expect(conversation).not.toHaveTextContent("{");
    expect(conversation).not.toHaveTextContent("}");
    expect(conversation).not.toHaveTextContent("Agent Steps");
    expect(conversation).not.toHaveTextContent("contents");
    expect(conversation).not.toHaveTextContent("event");
    expect(conversation).not.toHaveTextContent("control event");
    expect(conversation).not.toHaveTextContent("snowflake.run_sql");
    expect(conversation).not.toHaveTextContent("Trace payload");
    expect(screen.getAllByTestId("workspace-message")).toHaveLength(2);
  });

  it("renders error messages with error styling labels", () => {
    render(
      <ConversationThread
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[
          createMessage({
            id: "error-message",
            actor: "assistant",
            sender: "assistant",
            senderName: "Revenue assistant",
            timestamp: "2026-01-03T12:06:00Z",
            text: "The run failed while querying the warehouse.",
            error: true,
            category: "error",
          }),
        ]}
      />,
    );

    expect(
      screen.getByText("The run failed while querying the warehouse."),
    ).toBeInTheDocument();
    expect(screen.getByText("Error")).toBeInTheDocument();
    expect(screen.getByText("error")).toBeInTheDocument();
  });

  it("renders attached file chips for messages", () => {
    render(
      <ConversationThread
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[
          createMessage({
            id: "message-with-files",
            text: "Use these evidence files.",
            files: ["revenue.csv", "forecast.xlsx"],
          }),
        ]}
      />,
    );

    expect(screen.getByText("Use these evidence files.")).toBeInTheDocument();
    expect(screen.getByText("revenue.csv")).toBeInTheDocument();
    expect(screen.getByText("forecast.xlsx")).toBeInTheDocument();
  });

  it("renders contentBlocks fallback text when message text is empty", () => {
    render(
      <ConversationThread
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[
          createMessage({
            id: "content-block-message",
            actor: "assistant",
            sender: "assistant",
            senderName: "Revenue assistant",
            text: "",
            contentBlocks: [
              { type: "markdown", text: "Content block text fallback" },
              { type: "plain_text", content: "Content block content fallback" },
            ],
          }),
        ]}
      />,
    );

    expect(screen.getByText("Content block text fallback")).toBeInTheDocument();
    expect(
      screen.getByText("Content block content fallback"),
    ).toBeInTheDocument();
  });

  it("omits messages that only contain non-text content blocks", () => {
    render(
      <ConversationThread
        run={{ ...TEST_AGENT_WORKSPACE_RUN, plan: [], toolChoices: [] }}
        theme={workspaceDarkTheme}
        messages={[
          createMessage({
            id: "non-text-block-message",
            actor: "assistant",
            sender: "assistant",
            senderName: "Revenue assistant",
            text: "",
            contentBlocks: [
              { type: "image", url: "https://example.com/chart.png" },
              { type: "tool", output: "Do not render tool output" },
              { type: "status", text: "Do not render status text" },
              { type: "debug", message: "Do not render debug message" },
              { type: "trace", content: "Do not render trace content" },
              { type: "json", value: { nested: "Do not stringify" } },
            ],
          }),
        ]}
      />,
    );

    expect(screen.queryByTestId("workspace-message")).not.toBeInTheDocument();
    expect(
      screen.queryByText("Do not render tool output"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText("Do not render status text"),
    ).not.toBeInTheDocument();
    expect(screen.queryByText(/Do not stringify/)).not.toBeInTheDocument();
    expect(screen.getByText("No messages yet")).toBeInTheDocument();
  });

  it("does not stringify text-like blocks without an explicit text block type", () => {
    render(
      <ConversationThread
        run={{ ...TEST_AGENT_WORKSPACE_RUN, plan: [], toolChoices: [] }}
        theme={workspaceDarkTheme}
        messages={[
          createMessage({
            id: "missing-type-content-block-message",
            text: "",
            contentBlocks: [
              { summary: "Do not render summary fallback" },
              { output: "Do not render output fallback" },
              { result: { nested: "Do not stringify result" } },
            ],
          }),
        ]}
      />,
    );

    expect(screen.queryByTestId("workspace-message")).not.toBeInTheDocument();
    expect(
      screen.queryByText("Do not render summary fallback"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText("Do not render output fallback"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText(/Do not stringify result/),
    ).not.toBeInTheDocument();
    expect(screen.getByText("No messages yet")).toBeInTheDocument();
  });

  it("ignores non-string fields in explicit text content blocks", () => {
    render(
      <ConversationThread
        run={{ ...TEST_AGENT_WORKSPACE_RUN, plan: [], toolChoices: [] }}
        theme={workspaceDarkTheme}
        messages={[
          createMessage({
            id: "numeric-text-block-message",
            text: "",
            contentBlocks: [{ type: "text", text: 42, content: false }],
          }),
        ]}
      />,
    );

    expect(screen.queryByTestId("workspace-message")).not.toBeInTheDocument();
    expect(screen.queryByText("42")).not.toBeInTheDocument();
    expect(screen.queryByText("false")).not.toBeInTheDocument();
    expect(screen.getByText("No messages yet")).toBeInTheDocument();
  });

  it("uses run.plan and run.toolChoices as the empty-message fallback", () => {
    render(
      <ConversationThread
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[]}
      />,
    );

    expect(
      screen.getByText("Tool choice — snowflake.run_sql"),
    ).toBeInTheDocument();
    expect(screen.getByText("Selected: snowflake.run_sql")).toBeInTheDocument();
    expect(screen.queryByText("No messages yet")).not.toBeInTheDocument();
  });

  it("renders the empty state when there are no messages and no planning fallback", () => {
    render(
      <ConversationThread
        run={{ ...TEST_AGENT_WORKSPACE_RUN, plan: [], toolChoices: [] }}
        theme={workspaceDarkTheme}
        messages={[]}
      />,
    );

    expect(screen.getByText("No messages yet")).toBeInTheDocument();
  });

  it("renders the loading state while messages are loading", () => {
    render(
      <ConversationThread
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[]}
        isLoadingMessages
      />,
    );

    expect(
      screen.getByTestId("workspace-messages-loading"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Loading conversation messages…"),
    ).toBeInTheDocument();
  });

  it("renders the error state and calls the retry callback", () => {
    const retry = jest.fn();

    render(
      <ConversationThread
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[]}
        messagesError={new Error("Network unavailable")}
        onRetryMessages={retry}
      />,
    );

    expect(screen.getByTestId("workspace-messages-error")).toBeInTheDocument();
    expect(
      screen.getByText("Could not load conversation messages."),
    ).toBeInTheDocument();
    expect(screen.getByText("Network unavailable")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^retry$/i }));

    expect(retry).toHaveBeenCalledTimes(1);
  });

  it("does not reorder message hook data before rendering", () => {
    render(
      <ConversationThread
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[
          createMessage({
            id: "assistant-message",
            actor: "assistant",
            sender: "assistant",
            senderName: TEST_AGENT_WORKSPACE_RUN.agentName,
            timestamp: "2026-01-03T12:04:00Z",
            text: "Here is the answer.",
            category: "answer",
          }),
          createMessage({
            id: "user-message",
            timestamp: "2026-01-03T12:03:00Z",
            text: "Break down Q3 revenue.",
          }),
        ]}
      />,
    );

    const messages = screen.getAllByTestId("workspace-message");
    expect(messages[0]).toHaveTextContent("Here is the answer.");
    expect(messages[1]).toHaveTextContent("Break down Q3 revenue.");
    expect(
      screen.getByTestId("conversation-centered-column"),
    ).toBeInTheDocument();
  });

  it("formats ISO timestamps with fractional seconds in local time", () => {
    const timestamp = "2026-06-08T07:39:15.954663Z";

    render(
      <ConversationThread
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[createMessage({ id: "fractional-timestamp", timestamp })]}
      />,
    );

    expect(
      screen.getByText(getExpectedLocalTimestamp(timestamp)),
    ).toBeInTheDocument();
  });

  it("formats ISO timestamps without fractional seconds in local time", () => {
    const timestamp = "2026-06-08T07:39:15Z";

    render(
      <ConversationThread
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[createMessage({ id: "whole-second-timestamp", timestamp })]}
      />,
    );

    expect(
      screen.getByText(getExpectedLocalTimestamp(timestamp)),
    ).toBeInTheDocument();
  });

  it("falls back to invalid timestamp strings", () => {
    render(
      <ConversationThread
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[
          createMessage({
            id: "invalid-timestamp",
            timestamp: "not a timestamp",
          }),
        ]}
      />,
    );

    expect(screen.getByText("not a timestamp")).toBeInTheDocument();
  });

  it("preserves structurally invalid date strings instead of normalizing them", () => {
    render(
      <ConversationThread
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[
          createMessage({
            id: "invalid-calendar-timestamp",
            timestamp: "2026-02-30T12:00:00Z",
          }),
        ]}
      />,
    );

    expect(screen.getByText("2026-02-30T12:00:00Z")).toBeInTheDocument();
  });

  it("does not render raw fractional ISO timestamps", () => {
    const timestamp = "2026-06-08T07:39:15.954663";

    render(
      <ConversationThread
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[
          createMessage({ id: "raw-fractional-timestamp", timestamp }),
        ]}
      />,
    );

    expect(screen.queryByText(timestamp)).not.toBeInTheDocument();
    expect(screen.getByText("2026-06-08 07:39:15")).toBeInTheDocument();
  });
});

describe("StepListCard", () => {
  it("renders all plan steps with status markers and long labels", () => {
    const plan = [
      { id: "s1", index: 1, label: "Completed step", status: "DONE" as const },
      { id: "s2", index: 2, label: "Active step", status: "ACTIVE" as const },
      {
        id: "s3",
        index: 3,
        label:
          "This is an intentionally long plan label that should stay contained in the row layout",
        status: "PENDING" as const,
      },
    ];

    render(<StepListCard plan={plan} theme={workspaceDarkTheme} />);

    expect(screen.getByText("Completed step")).toBeInTheDocument();
    expect(screen.getByText("Active step")).toBeInTheDocument();
    expect(
      screen.getByText(/intentionally long plan label/i),
    ).toBeInTheDocument();
    expect(screen.getByText("RUNNING")).toBeInTheDocument();
    expect(screen.getByText("✓")).toBeInTheDocument();
  });
});

describe("ToolChoiceCard", () => {
  it("renders non-compact horizontal grid layout with selected summary and scores", () => {
    render(
      <ToolChoiceCard
        toolChoices={TEST_AGENT_WORKSPACE_RUN.toolChoices}
        theme={workspaceDarkTheme}
        compact={false}
      />,
    );

    expect(screen.getByTestId("tool-choice-layout-main")).toBeInTheDocument();
    expect(screen.getByText("Selected: snowflake.run_sql")).toBeInTheDocument();
    expect(screen.getByText("0.97")).toBeInTheDocument();
  });

  it("renders compact vertical layout", () => {
    render(
      <ToolChoiceCard
        toolChoices={TEST_AGENT_WORKSPACE_RUN.toolChoices}
        theme={workspaceDarkTheme}
        compact
      />,
    );

    expect(
      screen.getByTestId("tool-choice-layout-compact"),
    ).toBeInTheDocument();
  });
});

describe("WorkspacePromptInput", () => {
  beforeEach(() => {
    mockIsAttachmentUploadPending = false;
    mockUploadWorkspaceRunAttachment.mockReset();
    mockUploadWorkspaceRunAttachment.mockImplementation((payload, options) => {
      options?.onSuccess?.({
        id: `uploaded-${payload.file.name}`,
        filename: payload.file.name,
        mimeType: payload.file.type,
        sizeBytes: payload.file.size,
        createdAt: "2026-01-03T12:00:00Z",
        uri: `flow/${payload.file.name}`,
        filePath: `flow/${payload.file.name}`,
      });
      options?.onSettled?.();
    });
    mockUseGetWorkspaceEvidenceScopes.mockReset();
    mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
      data: { items: [] },
      isLoading: false,
    });
  });

  it("uses one disabled gate for empty and whitespace-only prompts", () => {
    const onSubmitPrompt = jest.fn();

    render(
      <WorkspacePromptInput
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        onSubmitPrompt={onSubmitPrompt}
      />,
    );

    const textarea = screen.getByLabelText("Continue run prompt");
    const sendButton = screen.getByTestId("workspace-prompt-send");

    expect(sendButton).toBeDisabled();
    fireEvent.click(sendButton);
    fireEvent.keyDown(textarea, { key: "Enter", ctrlKey: true });

    fireEvent.change(textarea, { target: { value: "   \n\t  " } });
    expect(sendButton).toBeDisabled();
    fireEvent.click(sendButton);
    fireEvent.keyDown(textarea, { key: "Enter", metaKey: true });

    expect(onSubmitPrompt).not.toHaveBeenCalled();
  });

  it("disables send while loading, submitting, or missing a persisted backend run id", () => {
    const onSubmitPrompt = jest.fn();
    const { rerender } = render(
      <WorkspacePromptInput
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        isLoading
        onSubmitPrompt={onSubmitPrompt}
      />,
    );

    const textarea = screen.getByLabelText("Continue run prompt");
    const sendButton = screen.getByTestId("workspace-prompt-send");

    fireEvent.change(textarea, { target: { value: "Check loading gate" } });
    expect(sendButton).toBeDisabled();
    fireEvent.click(sendButton);
    fireEvent.keyDown(textarea, { key: "Enter", ctrlKey: true });

    rerender(
      <WorkspacePromptInput
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        isSubmittingPrompt
        onSubmitPrompt={onSubmitPrompt}
      />,
    );
    fireEvent.change(screen.getByLabelText("Continue run prompt"), {
      target: { value: "Check submit gate" },
    });
    expect(screen.getByTestId("workspace-prompt-send")).toBeDisabled();
    fireEvent.click(screen.getByTestId("workspace-prompt-send"));
    fireEvent.keyDown(screen.getByLabelText("Continue run prompt"), {
      key: "Enter",
      metaKey: true,
    });

    rerender(
      <WorkspacePromptInput
        run={{ ...TEST_AGENT_WORKSPACE_RUN, id: "" }}
        runId="temporary-local-run-id"
        theme={workspaceDarkTheme}
        onSubmitPrompt={onSubmitPrompt}
      />,
    );
    fireEvent.change(screen.getByLabelText("Continue run prompt"), {
      target: { value: "Check missing run gate" },
    });
    expect(screen.getByTestId("workspace-prompt-send")).toBeDisabled();
    fireEvent.click(screen.getByTestId("workspace-prompt-send"));
    fireEvent.keyDown(screen.getByLabelText("Continue run prompt"), {
      key: "Enter",
      ctrlKey: true,
    });

    expect(onSubmitPrompt).not.toHaveBeenCalled();
  });

  it("renders Stop while cancellable or stopping and invokes the stop callback", () => {
    const onStopPrompt = jest.fn();
    const onSubmitPrompt = jest.fn();

    const { rerender } = render(
      <WorkspacePromptInput
        isPromptCancellable
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        onStopPrompt={onStopPrompt}
        onSubmitPrompt={onSubmitPrompt}
      />,
    );

    const stopButton = screen.getByRole("button", { name: /stop/i });

    expect(stopButton).toBeInTheDocument();
    expect(screen.getByTestId("workspace-prompt-send")).toBeInTheDocument();

    fireEvent.click(stopButton);

    expect(onStopPrompt).toHaveBeenCalledTimes(1);
    expect(onSubmitPrompt).not.toHaveBeenCalled();

    rerender(
      <WorkspacePromptInput
        isStopLoading
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        onStopPrompt={onStopPrompt}
        onSubmitPrompt={onSubmitPrompt}
      />,
    );

    const stoppingButton = screen.getByRole("button", { name: "Stopping…" });
    expect(stoppingButton).toBeInTheDocument();
    expect(stoppingButton).toBeDisabled();
    expect(stoppingButton).toHaveAttribute("aria-busy", "true");
  });

  it("delegates cancellable Stop states to the same stop callback", () => {
    const sharedStopPrompt = jest.fn();
    const onSubmitPrompt = jest.fn();

    const { rerender } = render(
      <WorkspacePromptInput
        isPromptCancellable
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        onStopPrompt={sharedStopPrompt}
        onSubmitPrompt={onSubmitPrompt}
      />,
    );

    fireEvent.click(screen.getByTestId("workspace-prompt-stop"));

    rerender(
      <WorkspacePromptInput
        isPromptCancellable
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        onStopPrompt={sharedStopPrompt}
        onSubmitPrompt={onSubmitPrompt}
      />,
    );

    fireEvent.click(screen.getByTestId("workspace-prompt-stop"));

    expect(sharedStopPrompt).toHaveBeenCalledTimes(2);
    expect(onSubmitPrompt).not.toHaveBeenCalled();
  });

  it("preserves prompt text and pending files after Stop", () => {
    const onStopPrompt = jest.fn();
    const onSubmitPrompt = jest.fn();

    render(
      <WorkspacePromptInput
        isPromptCancellable
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        onStopPrompt={onStopPrompt}
        onSubmitPrompt={onSubmitPrompt}
      />,
    );

    const textarea = screen.getByLabelText(
      "Continue run prompt",
    ) as HTMLTextAreaElement;
    const fileInput = screen.getByTestId(
      "workspace-attachment-input",
    ) as HTMLInputElement;
    const attachedFile = new File(["q3"], "stop-preserved.csv", {
      type: "text/csv",
    });

    fireEvent.change(textarea, { target: { value: "Keep this draft" } });
    fireEvent.change(fileInput, { target: { files: [attachedFile] } });

    expect(screen.getByText(/stop-preserved.csv/)).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("workspace-prompt-stop"));

    expect(onStopPrompt).toHaveBeenCalledTimes(1);
    expect(onSubmitPrompt).not.toHaveBeenCalled();
    expect(textarea.value).toBe("Keep this draft");
    expect(screen.getByText(/stop-preserved.csv/)).toBeInTheDocument();
  });

  it("disables send while attachment uploads are in-flight", () => {
    const onSubmitPrompt = jest.fn();
    let settleUpload: (() => void) | undefined;
    mockUploadWorkspaceRunAttachment.mockImplementation((payload, options) => {
      options?.onSuccess?.({
        id: `uploaded-${payload.file.name}`,
        filename: payload.file.name,
        mimeType: payload.file.type,
        sizeBytes: payload.file.size,
        createdAt: "2026-01-03T12:00:00Z",
        uri: `flow/${payload.file.name}`,
        filePath: `flow/${payload.file.name}`,
      });
      settleUpload = () => options?.onSettled?.();
    });

    render(
      <WorkspacePromptInput
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        onSubmitPrompt={onSubmitPrompt}
      />,
    );

    const textarea = screen.getByLabelText("Continue run prompt");
    const sendButton = screen.getByTestId("workspace-prompt-send");
    const attachedFile = new File(["q3"], "q3.csv", { type: "text/csv" });

    fireEvent.change(textarea, { target: { value: "Send with upload" } });
    expect(sendButton).not.toBeDisabled();

    fireEvent.change(screen.getByTestId("workspace-attachment-input"), {
      target: { files: [attachedFile] },
    });

    expect(sendButton).toBeDisabled();
    fireEvent.click(sendButton);
    fireEvent.keyDown(textarea, { key: "Enter", ctrlKey: true });
    expect(onSubmitPrompt).not.toHaveBeenCalled();

    act(() => {
      settleUpload?.();
    });
    expect(sendButton).not.toBeDisabled();
  });

  it("renders composer controls and supports interactions", () => {
    const onSubmitPrompt = jest.fn();
    const onAttach = jest.fn();
    const onSelectEvidenceScope = jest.fn();
    const onSelectAgent = jest.fn();

    render(
      <WorkspacePromptInput
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        onSubmitPrompt={onSubmitPrompt}
        onAttach={onAttach}
        onSelectEvidenceScope={onSelectEvidenceScope}
        onSelectAgent={onSelectAgent}
      />,
    );

    const textarea = screen.getByLabelText(
      "Continue run prompt",
    ) as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: "Check Q3 deltas" } });
    expect(textarea.value).toBe("Check Q3 deltas");

    fireEvent.keyDown(textarea, { key: "Enter", ctrlKey: true });
    expect(onSubmitPrompt).toHaveBeenCalledWith({
      text: "Check Q3 deltas",
      files: [],
      agentName: "finance_sql_agent",
    });
    fireEvent.keyDown(textarea, { key: "Enter", metaKey: true });
    expect(onSubmitPrompt).toHaveBeenCalledTimes(2);

    fireEvent.click(screen.getByRole("button", { name: /attach/i }));
    fireEvent.click(getEvidenceScopeTrigger());
    fireEvent.click(screen.getByRole("button", { name: /finance_sql_agent/i }));
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    expect(onAttach).toHaveBeenCalled();
    expect(onSelectEvidenceScope).toHaveBeenCalled();
    expect(onSelectAgent).toHaveBeenCalled();
    expect(
      screen.getByTestId("workspace-composer-centered-wrapper"),
    ).toBeInTheDocument();
  });

  it("opens the hidden file picker and uploads selected files", () => {
    const onAttach = jest.fn();

    render(
      <WorkspacePromptInput
        purpose="evidence"
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        onAttach={onAttach}
      />,
    );

    const fileInput = screen.getByTestId(
      "workspace-attachment-input",
    ) as HTMLInputElement;
    const fileInputClick = jest.spyOn(fileInput, "click");
    const attachedFile = new File(["q3"], "q3.csv", { type: "text/csv" });

    fireEvent.click(screen.getByRole("button", { name: /attach/i }));
    fireEvent.change(fileInput, { target: { files: [attachedFile] } });

    expect(onAttach).toHaveBeenCalledTimes(1);
    expect(fileInputClick).toHaveBeenCalledTimes(1);
    expect(fileInput).toHaveAttribute("type", "file");
    expect(screen.getByTestId("workspace-attachment-label")).toHaveAttribute(
      "for",
      fileInput.id,
    );
    expect(mockUploadWorkspaceRunAttachment).toHaveBeenCalledWith(
      {
        runId: TEST_AGENT_WORKSPACE_RUN.id,
        file: attachedFile,
        purpose: "evidence",
      },
      expect.objectContaining({ onSuccess: expect.any(Function) }),
    );
  });

  it("opens evidence scope choices and submits the selected scope", () => {
    const onSubmitPrompt = jest.fn();
    mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
      data: {
        items: [
          { scope: "finance_curated", tenantId: "tenant-1", runCount: 2 },
          {
            id: WORKSPACE_UUID_SCOPE_ID,
            scope: "legal_review",
            tenantId: "tenant-1",
            runCount: 1,
          },
        ],
      },
      isLoading: false,
    });

    render(
      <WorkspacePromptInput
        flowId="flow-1"
        tenantId="tenant-1"
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        onSubmitPrompt={onSubmitPrompt}
      />,
    );

    expect(mockUseGetWorkspaceEvidenceScopes).toHaveBeenCalledWith({
      flowId: "flow-1",
      tenantId: "tenant-1",
    });

    fireEvent.click(getEvidenceScopeTrigger());
    expect(
      screen.getByTestId("workspace-evidence-scope-popover"),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("option", { name: /legal_review/i }));
    expect(
      screen.queryByTestId("workspace-evidence-scope-popover"),
    ).not.toBeInTheDocument();

    const textarea = screen.getByLabelText(
      "Continue run prompt",
    ) as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: "Use legal docs" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    expect(onSubmitPrompt).toHaveBeenCalledWith(
      expect.objectContaining({
        text: "Use legal docs",
        evidenceScopeId: WORKSPACE_UUID_SCOPE_ID,
      }),
    );
  });

  it("includes evidenceScopeId only when the selected evidence scope is a UUID", () => {
    const onSubmitPrompt = jest.fn();
    mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
      data: {
        items: [
          { scope: "finance_curated", tenantId: "tenant-1", runCount: 2 },
          {
            id: WORKSPACE_UUID_SCOPE_ID,
            scope: WORKSPACE_UUID_SCOPE_ID,
            tenantId: "tenant-1",
            runCount: 1,
          },
        ],
      },
      isLoading: false,
    });

    render(
      <WorkspacePromptInput
        flowId="flow-1"
        tenantId="tenant-1"
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        onSubmitPrompt={onSubmitPrompt}
      />,
    );

    fireEvent.click(getEvidenceScopeTrigger());
    fireEvent.click(
      screen.getByRole("option", { name: new RegExp(WORKSPACE_UUID_SCOPE_ID) }),
    );

    fireEvent.change(screen.getByLabelText("Continue run prompt"), {
      target: { value: "Use UUID scope" },
    });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    expect(onSubmitPrompt).toHaveBeenCalledWith(
      expect.objectContaining({
        text: "Use UUID scope",
        evidenceScopeId: WORKSPACE_UUID_SCOPE_ID,
      }),
    );
  });

  it("passes evidenceScopeId for attachment uploads only when the selected scope is a UUID", () => {
    mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
      data: {
        items: [
          { scope: "finance_curated", tenantId: "tenant-1", runCount: 2 },
          {
            id: WORKSPACE_UUID_SCOPE_ID,
            scope: WORKSPACE_UUID_SCOPE_ID,
            tenantId: "tenant-1",
            runCount: 1,
          },
        ],
      },
      isLoading: false,
    });

    render(
      <WorkspacePromptInput
        purpose="evidence"
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
      />,
    );

    fireEvent.click(getEvidenceScopeTrigger());
    fireEvent.click(
      screen.getByRole("option", { name: new RegExp(WORKSPACE_UUID_SCOPE_ID) }),
    );

    const attachedFile = new File(["uuid"], "uuid-scope.csv", {
      type: "text/csv",
    });
    fireEvent.change(screen.getByTestId("workspace-attachment-input"), {
      target: { files: [attachedFile] },
    });

    expect(mockUploadWorkspaceRunAttachment).toHaveBeenCalledWith(
      {
        runId: TEST_AGENT_WORKSPACE_RUN.id,
        file: attachedFile,
        purpose: "evidence",
        evidenceScopeId: WORKSPACE_UUID_SCOPE_ID,
      },
      expect.objectContaining({ onSuccess: expect.any(Function) }),
    );
  });

  it("opens agent choices only when available agents are provided and submits the selected agent", () => {
    const onSubmitPrompt = jest.fn();

    render(
      <WorkspacePromptInput
        availableAgents={[
          "finance_sql_agent",
          "ops_agent",
          "finance_sql_agent",
          "  legal_agent  ",
          "",
        ]}
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        onSubmitPrompt={onSubmitPrompt}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /finance_sql_agent/i }));

    expect(screen.getByTestId("workspace-agent-popover")).toBeInTheDocument();
    expect(
      screen.getAllByRole("option", { name: "finance_sql_agent" }),
    ).toHaveLength(1);
    expect(
      screen.getByRole("option", { name: "ops_agent" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("option", { name: "legal_agent" }),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("option", { name: "ops_agent" }));
    expect(
      screen.queryByTestId("workspace-agent-popover"),
    ).not.toBeInTheDocument();

    const textarea = screen.getByLabelText(
      "Continue run prompt",
    ) as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: "Route to ops" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    expect(onSubmitPrompt).toHaveBeenCalledWith(
      expect.objectContaining({
        text: "Route to ops",
        agentName: "ops_agent",
      }),
    );
  });

  it("shows the current agent without opening a menu when available agents are not provided", () => {
    const onSelectAgent = jest.fn();

    render(
      <WorkspacePromptInput
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        onSelectAgent={onSelectAgent}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /finance_sql_agent/i }));

    expect(onSelectAgent).toHaveBeenCalled();
    expect(
      screen.queryByTestId("workspace-agent-popover"),
    ).not.toBeInTheDocument();
  });

  it("submits the structured payload with files, selected scope, and selected agent on Ctrl/Cmd+Enter", async () => {
    const onSubmitPrompt = jest.fn().mockResolvedValue(false);
    mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
      data: {
        items: [
          { scope: "finance_curated", tenantId: "tenant-1", runCount: 2 },
          {
            id: WORKSPACE_UUID_SCOPE_ID,
            scope: "legal_review",
            tenantId: "tenant-1",
            runCount: 1,
          },
        ],
      },
      isLoading: false,
    });

    render(
      <WorkspacePromptInput
        availableAgents={["finance_sql_agent", "ops_agent"]}
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        onSubmitPrompt={onSubmitPrompt}
      />,
    );

    const textarea = screen.getByLabelText(
      "Continue run prompt",
    ) as HTMLTextAreaElement;
    const fileInput = screen.getByTestId(
      "workspace-attachment-input",
    ) as HTMLInputElement;
    const attachedFile = new File(["q3"], "q3.csv", { type: "text/csv" });

    fireEvent.change(textarea, { target: { value: "Check Q3 deltas" } });
    fireEvent.change(fileInput, { target: { files: [attachedFile] } });
    expect(await screen.findByText(/q3.csv/)).toBeInTheDocument();

    fireEvent.click(getEvidenceScopeTrigger());
    fireEvent.click(screen.getByRole("option", { name: /legal_review/i }));
    fireEvent.click(screen.getByRole("button", { name: /finance_sql_agent/i }));
    fireEvent.click(screen.getByRole("option", { name: "ops_agent" }));

    fireEvent.keyDown(textarea, { key: "Enter", ctrlKey: true });

    await waitFor(() => {
      expect(onSubmitPrompt).toHaveBeenCalledWith(
        expect.objectContaining({
          text: "Check Q3 deltas",
          files: ["flow/q3.csv"],
          evidenceScopeId: WORKSPACE_UUID_SCOPE_ID,
          agentName: "ops_agent",
        }),
      );
    });
  });

  it("clears prompt and pending files only after a truthy submit result", async () => {
    const onSubmitPrompt = jest.fn().mockResolvedValue(true);

    render(
      <WorkspacePromptInput
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        onSubmitPrompt={onSubmitPrompt}
      />,
    );

    const textarea = screen.getByLabelText(
      "Continue run prompt",
    ) as HTMLTextAreaElement;
    const fileInput = screen.getByTestId(
      "workspace-attachment-input",
    ) as HTMLInputElement;
    const attachedFile = new File(["q3"], "q3.csv", { type: "text/csv" });

    fireEvent.change(textarea, { target: { value: "Check Q3 deltas" } });
    fireEvent.change(fileInput, { target: { files: [attachedFile] } });

    expect(screen.getByText(/q3.csv/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => expect(textarea.value).toBe(""));
    expect(screen.queryByText(/q3.csv/)).not.toBeInTheDocument();
    expect(onSubmitPrompt).toHaveBeenCalledWith(
      expect.objectContaining({
        text: "Check Q3 deltas",
        files: ["flow/q3.csv"],
      }),
    );
  });

  it("uploads selected files against the current run and removes chips locally", async () => {
    const onSubmitPrompt = jest.fn();

    render(
      <WorkspacePromptInput
        evidenceScopeLabel="scope-1"
        purpose="evidence"
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        onSubmitPrompt={onSubmitPrompt}
      />,
    );

    const fileInput = screen.getByTestId(
      "workspace-attachment-input",
    ) as HTMLInputElement;
    const attachedFile = new File(["pdf"], "receipt.pdf", {
      type: "application/pdf",
    });

    fireEvent.change(fileInput, { target: { files: [attachedFile] } });

    expect(mockUploadWorkspaceRunAttachment).toHaveBeenCalledWith(
      {
        runId: TEST_AGENT_WORKSPACE_RUN.id,
        file: attachedFile,
        purpose: "evidence",
      },
      expect.objectContaining({ onSuccess: expect.any(Function) }),
    );

    expect(await screen.findByText(/receipt.pdf/)).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", { name: /remove receipt.pdf/i }),
    );

    expect(screen.queryByText(/receipt.pdf/)).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Continue run prompt"), {
      target: { value: "Submit without removed files" },
    });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    expect(onSubmitPrompt).toHaveBeenCalledWith(
      expect.objectContaining({ files: [] }),
    );
  });

  it("disables attachment uploads until a run id exists", () => {
    const onAttach = jest.fn();

    render(
      <WorkspacePromptInput theme={workspaceDarkTheme} onAttach={onAttach} />,
    );

    const attachButton = screen.getByRole("button", { name: /attach/i });
    const fileInput = screen.getByTestId(
      "workspace-attachment-input",
    ) as HTMLInputElement;
    const attachedFile = new File(["q3"], "missing-run.csv", {
      type: "text/csv",
    });

    expect(attachButton).toHaveAttribute("aria-disabled", "true");
    expect(fileInput).toBeDisabled();
    expect(attachButton).toHaveAttribute(
      "title",
      "Attachments are enabled when this workspace has a persisted run or shared source flow.",
    );
    expect(
      screen.getByText(
        "Attachments are enabled when this workspace has a persisted run or shared source flow.",
      ),
    ).toBeInTheDocument();

    fireEvent.click(attachButton);
    fireEvent.change(fileInput, { target: { files: [attachedFile] } });

    expect(onAttach).not.toHaveBeenCalled();
    expect(mockUploadWorkspaceRunAttachment).not.toHaveBeenCalled();
    expect(screen.queryByText(/missing-run.csv/)).not.toBeInTheDocument();
  });

  it("uses an explicit runId prop for uploads when run is not available", () => {
    render(
      <WorkspacePromptInput
        runId="explicit-run-id"
        theme={workspaceDarkTheme}
      />,
    );

    const attachButton = screen.getByRole("button", { name: /attach/i });
    const fileInput = screen.getByTestId(
      "workspace-attachment-input",
    ) as HTMLInputElement;
    const attachedFile = new File(["q3"], "explicit-run.csv", {
      type: "text/csv",
    });

    expect(attachButton).toHaveAttribute("aria-disabled", "false");
    expect(fileInput).not.toBeDisabled();

    fireEvent.change(fileInput, { target: { files: [attachedFile] } });

    expect(mockUploadWorkspaceRunAttachment).toHaveBeenCalledWith(
      expect.objectContaining({
        runId: "explicit-run-id",
        file: attachedFile,
      }),
      expect.objectContaining({ onSuccess: expect.any(Function) }),
    );
    expect(screen.getByText(/explicit-run.csv/)).toBeInTheDocument();
  });

  it("renders safe attachment filenames and never renders absolute server paths", () => {
    mockUploadWorkspaceRunAttachment.mockImplementation((_payload, options) => {
      options?.onSuccess?.({
        id: "attachment-safe",
        filename: "/var/langflow/uploads/../safe-report.txt",
        mimeType: "text/plain",
        sizeBytes: 4,
        createdAt: "2026-01-03T12:00:00Z",
        uri: "flow/safe-report.txt",
        filePath: "flow/safe-report.txt",
      });
      options?.onSettled?.();
    });

    render(
      <WorkspacePromptInput
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
      />,
    );

    fireEvent.change(screen.getByTestId("workspace-attachment-input"), {
      target: {
        files: [
          new File(["safe"], "../safe-report.txt", { type: "text/plain" }),
        ],
      },
    });

    expect(screen.getByText(/safe-report.txt/)).toBeInTheDocument();
    expect(screen.queryByText(/var\/langflow/)).not.toBeInTheDocument();
    expect(screen.queryByText(/\.\./)).not.toBeInTheDocument();
  });

  it("shows a retryable upload error without duplicating the chip", () => {
    mockUploadWorkspaceRunAttachment.mockImplementationOnce(
      (_payload, options) => {
        options?.onError?.(new Error("Upload failed on backend /tmp/private"));
        options?.onSettled?.();
      },
    );

    render(
      <WorkspacePromptInput
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
      />,
    );

    const failedFile = new File(["retry"], "retry.txt", { type: "text/plain" });
    fireEvent.change(screen.getByTestId("workspace-attachment-input"), {
      target: { files: [failedFile] },
    });

    expect(screen.getByRole("alert")).toHaveTextContent("Upload failed");
    expect(screen.getAllByTestId("workspace-attachment-chip")).toHaveLength(1);

    mockUploadWorkspaceRunAttachment.mockImplementationOnce(
      (_payload, options) => {
        options?.onSuccess?.({
          id: "attachment-retry",
          filename: "retry.txt",
          mimeType: "text/plain",
          sizeBytes: 5,
          createdAt: "2026-01-03T12:00:00Z",
          uri: "flow/retry.txt",
          filePath: "flow/retry.txt",
        });
        options?.onSettled?.();
      },
    );

    fireEvent.click(screen.getByRole("button", { name: /^retry$/i }));

    expect(mockUploadWorkspaceRunAttachment).toHaveBeenCalledTimes(2);
    expect(screen.getAllByTestId("workspace-attachment-chip")).toHaveLength(1);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("preserves prompt and pending files when submit returns false or throws", async () => {
    const onSubmitPrompt = jest
      .fn()
      .mockResolvedValueOnce(false)
      .mockRejectedValueOnce(new Error("Submit failed"));

    render(
      <WorkspacePromptInput
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        onSubmitPrompt={onSubmitPrompt}
      />,
    );

    const textarea = screen.getByLabelText(
      "Continue run prompt",
    ) as HTMLTextAreaElement;
    const fileInput = screen.getByTestId(
      "workspace-attachment-input",
    ) as HTMLInputElement;
    const attachedFile = new File(["q3"], "retry.csv", {
      type: "text/csv",
    });

    fireEvent.change(textarea, { target: { value: "Retry this run" } });
    fireEvent.change(fileInput, { target: { files: [attachedFile] } });

    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => expect(onSubmitPrompt).toHaveBeenCalledTimes(1));
    expect(textarea.value).toBe("Retry this run");
    expect(screen.getByText(/retry.csv/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => expect(onSubmitPrompt).toHaveBeenCalledTimes(2));
    expect(textarea.value).toBe("Retry this run");
    expect(screen.getByText(/retry.csv/)).toBeInTheDocument();
  });
});
