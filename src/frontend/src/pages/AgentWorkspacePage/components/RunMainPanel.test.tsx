import { fireEvent, render, screen } from "@testing-library/react";

import type { WorkspaceRunMessageRead } from "@/controllers/API/queries/workspace";
import { MOCK_AGENT_WORKSPACE_RUN } from "../__fixtures__/agentWorkspaceRunFixtures";
import { workspaceDarkTheme } from "../theme";
import { RunMainPanel } from "./RunMainPanel";

jest.mock(
  "@/controllers/API/queries/workspace/use-post-run-attachment",
  () => ({
    usePostWorkspaceRunAttachment: () => ({ mutate: jest.fn() }),
  }),
);

jest.mock(
  "@/controllers/API/queries/workspace/use-get-evidence-scopes",
  () => ({
    useGetWorkspaceEvidenceScopes: () => ({
      data: { items: [] },
      isLoading: false,
    }),
  }),
);

const createMessage = (
  overrides: Partial<WorkspaceRunMessageRead> = {},
): WorkspaceRunMessageRead => ({
  id: "message-1",
  sessionId: "session-1",
  timestamp: "2026-01-03T12:03:00Z",
  actor: "user",
  sender: "user",
  senderName: "Workspace user",
  text: "Conversation message from the API",
  files: [],
  error: false,
  edit: false,
  category: "message",
  contentBlocks: [],
  ...overrides,
});

describe("RunMainPanel", () => {
  it("renders the local/default session empty state and allows initial run creation prompts", () => {
    const onSubmitPrompt = jest.fn();

    render(
      <RunMainPanel
        theme={workspaceDarkTheme}
        emptySessionTitle="Default Session"
        emptySessionAgentName="default_agent"
        onSubmitPrompt={onSubmitPrompt}
      />,
    );

    expect(screen.getByTestId("empty-workspace-session")).toBeInTheDocument();
    expect(screen.getByText("Local session")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Default Session" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /attach/i })).toBeDisabled();

    fireEvent.change(screen.getByLabelText("Continue run prompt"), {
      target: { value: "Create the first workspace run" },
    });
    expect(screen.getByTestId("workspace-prompt-send")).not.toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    expect(onSubmitPrompt).toHaveBeenCalledWith({
      text: "Create the first workspace run",
      files: [],
      agentName: "default_agent",
    });
  });

  it("renders the selected-run loading state when detail is still loading", () => {
    render(
      <RunMainPanel
        theme={workspaceDarkTheme}
        runId="run-loading"
        isLoadingRun
      />,
    );

    expect(screen.getByTestId("workspace-run-loading")).toBeInTheDocument();
    expect(screen.getByText("Workspace run")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Loading run..." }),
    ).toBeInTheDocument();
  });

  it("renders selected run detail, conversation messages, run header actions, and trace console", () => {
    const onBranchRun = jest.fn();
    const onExportRun = jest.fn();
    const onOpenRunMenu = jest.fn();

    render(
      <RunMainPanel
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[createMessage()]}
        onBranchRun={onBranchRun}
        onExportRun={onExportRun}
        onOpenRunMenu={onOpenRunMenu}
      />,
    );

    expect(screen.getByTestId("workspace-run-detail")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Q3 revenue analysis" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Conversation message from the API"),
    ).toBeInTheDocument();
    expect(screen.getByTestId("trace-console-bar")).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", { name: "Branch workspace run" }),
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Export workspace run" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Open run menu" }));

    expect(onBranchRun).toHaveBeenCalledTimes(1);
    expect(onExportRun).toHaveBeenCalledTimes(1);
    expect(onOpenRunMenu).toHaveBeenCalledTimes(1);
  });

  it("does not render center workspace tab controls for persisted runs", () => {
    render(
      <RunMainPanel
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={[createMessage()]}
      />,
    );

    for (const tabLabel of [
      "Overview",
      "Guardrails",
      "Evidence",
      "Trace",
      "Memory",
      "Ops",
    ]) {
      expect(
        screen.queryByRole("tab", { name: tabLabel }),
      ).not.toBeInTheDocument();
    }
  });

  it.each(["evidence", "trace"] as const)(
    "keeps ConversationThread rendered when activeTab is %s",
    (activeTab) => {
      render(
        <RunMainPanel
          run={MOCK_AGENT_WORKSPACE_RUN}
          theme={workspaceDarkTheme}
          activeTab={activeTab}
          messages={[createMessage()]}
        />,
      );

      expect(
        screen.getByText("Conversation message from the API"),
      ).toBeInTheDocument();
      expect(
        screen.queryByTestId(`main-${activeTab}-panel`),
      ).not.toBeInTheDocument();
      expect(screen.getByTestId("trace-console-bar")).toBeInTheDocument();
    },
  );

  it("keeps bottom raw events state independent from the main trace panel retry state", () => {
    const onRetryTrace = jest.fn();
    const onRetryBottomRawEvents = jest.fn();

    const { rerender } = render(
      <RunMainPanel
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        activeTab="overview"
        traceConsoleTab="raw"
        traceError={new Error("Main trace API failed")}
        onRetryTrace={onRetryTrace}
      />,
    );

    expect(screen.queryByText("Main trace API failed")).not.toBeInTheDocument();
    expect(screen.getByText("Execution plan finalized")).toBeInTheDocument();

    rerender(
      <RunMainPanel
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        activeTab="overview"
        traceConsoleTab="raw"
        bottomRawEventsError={new Error("Bottom raw events API failed")}
        onRetryBottomRawEvents={onRetryBottomRawEvents}
        traceError={new Error("Main trace API failed")}
        onRetryTrace={onRetryTrace}
      />,
    );

    expect(
      screen.getByText("Bottom raw events API failed"),
    ).toBeInTheDocument();
    expect(screen.queryByText("Main trace API failed")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRetryBottomRawEvents).toHaveBeenCalledTimes(1);
    expect(onRetryTrace).not.toHaveBeenCalled();
  });

  it("forwards bottom raw events loading state to the raw trace console tab", () => {
    render(
      <RunMainPanel
        run={{ ...MOCK_AGENT_WORKSPACE_RUN, traceEvents: [] }}
        theme={workspaceDarkTheme}
        traceConsoleTab="raw"
        bottomRawEventsLoading
      />,
    );

    expect(screen.getByTestId("trace-raw-events-loading")).toBeInTheDocument();
    expect(screen.getByText("Loading raw events...")).toBeInTheDocument();
  });

  it("passes selected-run loading state to the composer send gate", () => {
    const onSubmitPrompt = jest.fn();

    render(
      <RunMainPanel
        run={MOCK_AGENT_WORKSPACE_RUN}
        runId={MOCK_AGENT_WORKSPACE_RUN.id}
        theme={workspaceDarkTheme}
        activeTab="overview"
        messages={[]}
        isLoadingRun
        onSubmitPrompt={onSubmitPrompt}
      />,
    );

    const textarea = screen.getByLabelText("Continue run prompt");
    fireEvent.change(textarea, {
      target: { value: "Follow up while loading" },
    });

    expect(screen.getByTestId("workspace-prompt-send")).toBeDisabled();
    fireEvent.click(screen.getByTestId("workspace-prompt-send"));
    fireEvent.keyDown(textarea, { key: "Enter", ctrlKey: true });
    expect(onSubmitPrompt).not.toHaveBeenCalled();
  });

  it("passes submit in-flight state to the composer send gate", () => {
    const onSubmitPrompt = jest.fn();

    render(
      <RunMainPanel
        run={MOCK_AGENT_WORKSPACE_RUN}
        runId={MOCK_AGENT_WORKSPACE_RUN.id}
        theme={workspaceDarkTheme}
        activeTab="overview"
        messages={[]}
        isSubmittingPrompt
        onSubmitPrompt={onSubmitPrompt}
      />,
    );

    const textarea = screen.getByLabelText("Continue run prompt");
    fireEvent.change(textarea, {
      target: { value: "Follow up while submitting" },
    });

    expect(screen.getByTestId("workspace-prompt-send")).toBeDisabled();
    fireEvent.click(screen.getByTestId("workspace-prompt-send"));
    fireEvent.keyDown(textarea, { key: "Enter", metaKey: true });
    expect(onSubmitPrompt).not.toHaveBeenCalled();
  });

  it("forwards prompt submissions from persisted run context with run agent selection", () => {
    const onSubmitPrompt = jest.fn();

    render(
      <RunMainPanel
        run={MOCK_AGENT_WORKSPACE_RUN}
        runId="persisted-run-id"
        theme={workspaceDarkTheme}
        activeTab="overview"
        messages={[]}
        onSubmitPrompt={onSubmitPrompt}
      />,
    );

    fireEvent.change(screen.getByLabelText("Continue run prompt"), {
      target: { value: "Follow up on the selected run" },
    });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    expect(onSubmitPrompt).toHaveBeenCalledWith({
      text: "Follow up on the selected run",
      files: [],
      agentName: MOCK_AGENT_WORKSPACE_RUN.agentName,
    });
  });
});
