import { fireEvent, render, screen } from "@testing-library/react";

import type { WorkspaceRunMessageRead } from "@/controllers/API/queries/workspace/use-get-run-messages";
import { ConversationThread } from "../components/ConversationThread";
import { StepListCard } from "../components/StepListCard";
import { ToolChoiceCard } from "../components/ToolChoiceCard";
import { WorkspacePromptInput } from "../components/WorkspacePromptInput";
import { MOCK_AGENT_WORKSPACE_RUN } from "../constants";
import { workspaceDarkTheme } from "../theme";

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

describe("ConversationThread", () => {
  it("renders user messages from message hook data", () => {
    render(
      <ConversationThread
        run={MOCK_AGENT_WORKSPACE_RUN}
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

    expect(screen.getByText("Workspace user")).toBeInTheDocument();
    expect(screen.getByText("Break down Q3 revenue.")).toBeInTheDocument();
    expect(screen.getByText("message")).toBeInTheDocument();
    expect(screen.getByText("PM")).toBeInTheDocument();
    expect(screen.getAllByTestId("workspace-message")).toHaveLength(1);
  });

  it("renders assistant messages from message hook data", () => {
    render(
      <ConversationThread
        run={MOCK_AGENT_WORKSPACE_RUN}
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

  it("renders tool messages from message hook data", () => {
    render(
      <ConversationThread
        run={MOCK_AGENT_WORKSPACE_RUN}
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

    expect(screen.getByText("snowflake.run_sql")).toBeInTheDocument();
    expect(screen.getByText("Returned 42 rows.")).toBeInTheDocument();
    expect(screen.getByText("tool")).toBeInTheDocument();
    expect(screen.getByText("TL")).toBeInTheDocument();
  });

  it("renders error messages with error styling labels", () => {
    render(
      <ConversationThread
        run={MOCK_AGENT_WORKSPACE_RUN}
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
        run={MOCK_AGENT_WORKSPACE_RUN}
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
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[
          createMessage({
            id: "content-block-message",
            actor: "assistant",
            sender: "assistant",
            senderName: "Revenue assistant",
            text: "",
            contentBlocks: [
              { summary: "Content block summary fallback" },
              { output: "Content block output fallback" },
            ],
          }),
        ]}
      />,
    );

    expect(
      screen.getByText("Content block summary fallback"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Content block output fallback"),
    ).toBeInTheDocument();
  });

  it("uses run.plan and run.toolChoices as the empty-message fallback", () => {
    render(
      <ConversationThread
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[]}
      />,
    );

    expect(
      screen.getByText("Tool choice — why Snowflake SQL"),
    ).toBeInTheDocument();
    expect(screen.getByText("Selected: snowflake.run_sql")).toBeInTheDocument();
    expect(screen.queryByText("No messages yet")).not.toBeInTheDocument();
  });

  it("renders the empty state when there are no messages and no planning fallback", () => {
    render(
      <ConversationThread
        run={{ ...MOCK_AGENT_WORKSPACE_RUN, plan: [], toolChoices: [] }}
        theme={workspaceDarkTheme}
        messages={[]}
      />,
    );

    expect(screen.getByText("No messages yet")).toBeInTheDocument();
  });

  it("renders the loading state while messages are loading", () => {
    render(
      <ConversationThread
        run={MOCK_AGENT_WORKSPACE_RUN}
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
        run={MOCK_AGENT_WORKSPACE_RUN}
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

    fireEvent.click(screen.getByRole("button", { name: /retry/i }));

    expect(retry).toHaveBeenCalledTimes(1);
  });

  it("orders message hook data chronologically before rendering", () => {
    render(
      <ConversationThread
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[
          createMessage({
            id: "assistant-message",
            actor: "assistant",
            sender: "assistant",
            senderName: MOCK_AGENT_WORKSPACE_RUN.agentName,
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
    expect(messages[0]).toHaveTextContent("Break down Q3 revenue.");
    expect(messages[1]).toHaveTextContent("Here is the answer.");
    expect(
      screen.getByTestId("conversation-centered-column"),
    ).toBeInTheDocument();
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
        toolChoices={MOCK_AGENT_WORKSPACE_RUN.toolChoices}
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
        toolChoices={MOCK_AGENT_WORKSPACE_RUN.toolChoices}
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
  it("renders composer controls and supports interactions", () => {
    const onSubmitPrompt = jest.fn();
    const onAttach = jest.fn();
    const onSelectEvidenceScope = jest.fn();
    const onSelectAgent = jest.fn();

    render(
      <WorkspacePromptInput
        run={MOCK_AGENT_WORKSPACE_RUN}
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
    expect(onSubmitPrompt).toHaveBeenCalledWith("Check Q3 deltas");
    fireEvent.keyDown(textarea, { key: "Enter", metaKey: true });
    expect(onSubmitPrompt).toHaveBeenCalledTimes(2);

    fireEvent.click(screen.getByRole("button", { name: /attach/i }));
    fireEvent.click(screen.getByRole("button", { name: /finance_curated/i }));
    fireEvent.click(screen.getByRole("button", { name: /finance_sql_agent/i }));
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    expect(onAttach).toHaveBeenCalled();
    expect(onSelectEvidenceScope).toHaveBeenCalled();
    expect(onSelectAgent).toHaveBeenCalled();
    expect(
      screen.getByTestId("workspace-composer-centered-wrapper"),
    ).toBeInTheDocument();
  });
});
