import { fireEvent, render, screen } from "@testing-library/react";

import type { WorkspaceRunMessageRead } from "@/controllers/API/queries/workspace/use-get-run-messages";

import { MOCK_AGENT_WORKSPACE_RUN } from "../constants";
import { workspaceDarkTheme } from "../theme";
import { ConversationThread } from "../components/ConversationThread";
import { StepListCard } from "../components/StepListCard";
import { ToolChoiceCard } from "../components/ToolChoiceCard";
import { WorkspacePromptInput } from "../components/WorkspacePromptInput";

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
  it("renders backend messages as the chronological conversation timeline", () => {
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
            files: ["revenue.csv"],
          }),
        ]}
      />,
    );

    expect(screen.getByText("Break down Q3 revenue.")).toBeInTheDocument();
    expect(screen.getByText("Here is the answer.")).toBeInTheDocument();
    expect(screen.getByText("revenue.csv")).toBeInTheDocument();
    expect(screen.getByText("answer")).toBeInTheDocument();
    expect(
      screen.getByTestId("conversation-centered-column"),
    ).toBeInTheDocument();
  });

  it("renders loading, error, planning fallback, and empty states", () => {
    const retry = jest.fn();
    const { rerender } = render(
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

    rerender(
      <ConversationThread
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[]}
        messagesError={new Error("Network unavailable")}
        onRetryMessages={retry}
      />,
    );

    expect(screen.getByTestId("workspace-messages-error")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /retry/i }));
    expect(retry).toHaveBeenCalled();

    rerender(
      <ConversationThread
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[]}
      />,
    );

    expect(
      screen.getByText("Tool choice — why Snowflake SQL"),
    ).toBeInTheDocument();

    rerender(
      <ConversationThread
        run={{ ...MOCK_AGENT_WORKSPACE_RUN, plan: [], toolChoices: [] }}
        theme={workspaceDarkTheme}
        messages={[]}
      />,
    );

    expect(screen.getByText("No messages yet")).toBeInTheDocument();
  });

  it("renders content block fallbacks and error visual labels", () => {
    render(
      <ConversationThread
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[
          createMessage({
            id: "tool-error",
            actor: "tool",
            sender: "tool",
            senderName: "snowflake.run_sql",
            text: "",
            error: true,
            category: "tool",
            contentBlocks: [{ output: "Tool failed with timeout" }],
          }),
        ]}
      />,
    );

    expect(screen.getByText("snowflake.run_sql")).toBeInTheDocument();
    expect(screen.getByText("Tool failed with timeout")).toBeInTheDocument();
    expect(screen.getByText("Error")).toBeInTheDocument();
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
