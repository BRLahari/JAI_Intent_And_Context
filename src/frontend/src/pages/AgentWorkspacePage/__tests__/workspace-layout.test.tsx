import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";

import type { WorkspaceRunMessageRead } from "@/controllers/API/queries/workspace/use-get-run-messages";
import type { WorkspacePromptComposer } from "@/features/agent-workspace/components/WorkspacePromptInput";
import { TEST_AGENT_WORKSPACE_RUN } from "../__fixtures__/agentWorkspaceRunFixtures";
import { RunHeader } from "../components/RunHeader";
import { RunInspectorPanel } from "../components/RunInspectorPanel";
import { RunMainPanel } from "../components/RunMainPanel";
import { WorkspaceTopBar } from "../components/WorkspaceTopBar";
import {
  applyWorkspaceRunEventReduction,
  reduceWorkspaceRunEvent,
} from "../hooks/workspaceRunEventsReducer";
import { workspaceDarkTheme } from "../theme";
import type {
  AgentWorkspaceRun,
  InspectorSectionMap,
  TraceTab,
  WorkspaceTab,
} from "../types";

function buildInspectorSections(): InspectorSectionMap {
  return {
    overview: {
      data: TEST_AGENT_WORKSPACE_RUN,
      isLoading: false,
    },
    guardrails: {
      data: {
        summary: TEST_AGENT_WORKSPACE_RUN.guardrails,
        checks: TEST_AGENT_WORKSPACE_RUN.guardrailChecks,
        events: TEST_AGENT_WORKSPACE_RUN.guardrailEvents,
      },
      isLoading: false,
    },
    evidence: {
      data: {
        summaryCards: [
          {
            id: "sources",
            label: "Sources",
            value: String(TEST_AGENT_WORKSPACE_RUN.evidenceSources.length),
          },
        ],
        sourceRows: TEST_AGENT_WORKSPACE_RUN.evidenceSources.map((source) => ({
          id: source.id,
          name: source.name,
          typeLabel: source.type,
          freshnessLabel: source.freshness,
          confidenceLabel: `${Math.round(source.confidence * 100)}%`,
          detail: `${source.type} · fresh ${source.freshness} · conf ${Math.round(source.confidence * 100)}%`,
          confidence: source.confidence,
          freshnessScore: source.freshnessScore,
          metadata: source.metadata,
        })),
        confidenceLabel: "95%",
        freshnessLabel: TEST_AGENT_WORKSPACE_RUN.evidence.freshness,
        freshnessItems: TEST_AGENT_WORKSPACE_RUN.evidenceSources.map(
          (source) => ({
            id: `${source.id}-freshness`,
            label: source.name,
            valueLabel: source.freshness,
            freshnessScore: source.freshnessScore,
          }),
        ),
      },
      isLoading: false,
    },
    trace: {
      data: {
        trace: TEST_AGENT_WORKSPACE_RUN.trace,
        traceEvents: TEST_AGENT_WORKSPACE_RUN.traceEvents,
        retryGroups: TEST_AGENT_WORKSPACE_RUN.trace.retryGroups,
        latencySamples: TEST_AGENT_WORKSPACE_RUN.latencySamples,
        metrics: TEST_AGENT_WORKSPACE_RUN.metrics,
      },
      isLoading: false,
    },
    memory: {
      data: {
        items: TEST_AGENT_WORKSPACE_RUN.memoryLedger.map((row) => ({
          ...row,
          displayKey: row.key,
          displayValue: row.value || "—",
          displayText: row.value ? `${row.key} = ${row.value}` : row.key,
          canRollback: row.rollbackAllowed === true,
        })),
        safetySummary: [],
      },
      isLoading: false,
    },
    ops: {
      data: {
        evalMetrics: TEST_AGENT_WORKSPACE_RUN.opsEvalMetrics,
        latencySamples: TEST_AGENT_WORKSPACE_RUN.latencySamples,
        signals: [],
        regressionWatch: {
          openCount: 0,
          label: "open regressions",
          trendPoints: [],
        },
        summary: {
          retryCount: TEST_AGENT_WORKSPACE_RUN.metrics.retryCount,
          spikeCount: TEST_AGENT_WORKSPACE_RUN.metrics.spikeCount,
          eventCount: TEST_AGENT_WORKSPACE_RUN.metrics.eventCount,
          budgetUsedLabel: TEST_AGENT_WORKSPACE_RUN.metrics.budgetUsedLabel,
        },
        computedAt: null,
      },
      isLoading: false,
    },
  };
}

const mockUploadWorkspaceRunAttachment = jest.fn();
const mockUseGetWorkspaceEvidenceScopes = jest.fn();

jest.mock("@/components/core/chatComponents/ContentBlockDisplay", () => ({
  ContentBlockDisplay: () => null,
}));

jest.mock("@/components/core/sanitizedMarkdown", () => ({
  SanitizedMarkdown: ({ chatMessage }: { chatMessage: string }) => (
    <span>{chatMessage}</span>
  ),
}));

jest.mock(
  "@/controllers/API/queries/workspace/use-post-run-attachment",
  () => ({
    usePostWorkspaceRunAttachment: () => ({
      mutate: mockUploadWorkspaceRunAttachment,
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

const WORKSPACE_TAB_NAMES = [
  "Overview",
  "Guardrails",
  "Evidence",
  "Trace",
  "Memory",
  "Ops",
] as const;

const INSPECTOR_CONTENT_BY_TAB: Record<WorkspaceTab, RegExp> = {
  overview: /current run/i,
  guardrails: /policy & guardrail center/i,
  evidence: /where this answer came from/i,
  trace: /trace · stage timeline/i,
  memory: /memory ledger/i,
  ops: /eval health/i,
};

const CONVERSATION_USER_PROMPT =
  /Assess Q3 revenue risk by product line and draft leadership brief\./i;
const CONVERSATION_RESULT_SUMMARY =
  /Q3 revenue increased 8\.4% overall versus Q2/i;

const RUN_MESSAGES: WorkspaceRunMessageRead[] = [
  {
    id: "message-user-q3-risk",
    sessionId: "session-q3-revenue",
    timestamp: "2026-01-03T12:03:00Z",
    actor: "user",
    sender: "user",
    senderName: "You",
    text: "Assess Q3 revenue risk by product line and draft leadership brief.",
    files: [],
    error: false,
    edit: false,
    category: "message",
    contentBlocks: [],
  },
  {
    id: "message-assistant-q3-risk",
    sessionId: "session-q3-revenue",
    timestamp: "2026-01-03T12:04:00Z",
    actor: "assistant",
    sender: "assistant",
    senderName: TEST_AGENT_WORKSPACE_RUN.agentName,
    text: "Q3 revenue increased 8.4% overall versus Q2, led by Enterprise and Mid-Market growth.",
    files: [],
    error: false,
    edit: false,
    category: "answer",
    contentBlocks: [],
  },
];

function StreamingRunMainPanelHarness() {
  const runId = "run-stream-preserve";
  const [traceHeight, setTraceHeight] = useState(260);
  const [workspaceRunsById, setWorkspaceRunsById] = useState<
    Record<string, AgentWorkspaceRun>
  >({
    [runId]: {
      ...TEST_AGENT_WORKSPACE_RUN,
      id: runId,
      traceEvents: [],
    },
  });

  const dispatchMockStreamEvent = () => {
    const reduction = reduceWorkspaceRunEvent(
      {
        type: "trace.event.created",
        data: JSON.stringify({
          runId,
          payload: {
            traceEvent: {
              id: "trace-event-streamed",
              timestamp: "2026-01-03T12:05:00Z",
              laneId: "trace",
              level: "info",
              message: "Streamed trace event preserved panel state",
            },
          },
        }),
      },
      runId,
    );

    setWorkspaceRunsById((currentRuns) =>
      applyWorkspaceRunEventReduction(currentRuns, reduction),
    );
  };

  return (
    <div>
      <button onClick={() => setTraceHeight(312)} type="button">
        Set trace height
      </button>
      <button onClick={dispatchMockStreamEvent} type="button">
        Dispatch mocked stream event
      </button>
      <RunMainPanel
        run={workspaceRunsById[runId]}
        theme={workspaceDarkTheme}
        traceHeight={traceHeight}
        onTraceHeightChange={setTraceHeight}
      />
    </div>
  );
}

function SynchronizedWorkspaceHarness() {
  const [activeTab, setActiveTab] = useState<WorkspaceTab>("overview");
  const [traceConsoleTab, setTraceConsoleTab] = useState<TraceTab>("timeline");
  const [traceCollapsed, setTraceCollapsed] = useState(false);
  const [traceHeight, setTraceHeight] = useState(260);

  return (
    <div>
      <section aria-label="Main panel">
        <RunMainPanel
          run={{ ...TEST_AGENT_WORKSPACE_RUN, status: "RUNNING" }}
          theme={workspaceDarkTheme}
          messages={RUN_MESSAGES}
          traceConsoleTab={traceConsoleTab}
          onTraceConsoleTabChange={setTraceConsoleTab}
          traceCollapsed={traceCollapsed}
          onTraceCollapsedChange={setTraceCollapsed}
          traceHeight={traceHeight}
          onTraceHeightChange={setTraceHeight}
        />
      </section>
      <section aria-label="Inspector panel">
        <RunInspectorPanel
          activeTab={activeTab}
          onTabChange={setActiveTab}
          run={TEST_AGENT_WORKSPACE_RUN}
          sessionState="persisted-run"
          sections={buildInspectorSections()}
          tabDots={{}}
          theme={workspaceDarkTheme}
        />
      </section>
    </div>
  );
}

describe("Agent workspace header and tabs", () => {
  beforeEach(() => {
    mockUploadWorkspaceRunAttachment.mockReset();
    mockUseGetWorkspaceEvidenceScopes.mockReset();
    mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
      data: { items: [] },
      isLoading: false,
    });
  });

  it("WorkspaceTopBar renders run context, stage chips, and new action labels without legacy props", () => {
    render(
      <WorkspaceTopBar
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        onRun={jest.fn()}
        onStop={jest.fn()}
        onRefresh={jest.fn()}
        onToggleLock={jest.fn()}
        approvalPendingCount={1}
        notificationAttentionCount={2}
      />,
    );
    expect(screen.queryByText(/jai/i)).not.toBeInTheDocument();
    expect(screen.getByText("PROD · us-east-1")).toBeInTheDocument();
    expect(screen.getByText("finance_ro")).toBeInTheDocument();
    expect(screen.getByText("tenant: acme")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Run prompt" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Stop run" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Refresh run" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Toggle scope lock" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", {
        name: "Open approvals, 1 approval pending",
      }),
    ).toHaveTextContent("1 approval pending");
    expect(
      screen.getByRole("button", {
        name: "Open notifications, 2 attention items",
      }),
    ).toBeInTheDocument();
  });

  it("RunHeader is compact and keeps key controls", () => {
    render(
      <RunHeader run={TEST_AGENT_WORKSPACE_RUN} theme={workspaceDarkTheme} />,
    );
    expect(
      screen.getByRole("heading", { name: TEST_AGENT_WORKSPACE_RUN.title }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Branch workspace run" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Export workspace run" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Open run menu" }),
    ).toBeInTheDocument();
  });

  it("RunHeader disables all run actions while another action is pending", () => {
    render(
      <RunHeader
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        isExportingRun
      />,
    );

    expect(
      screen.getByRole("button", { name: "Branch workspace run" }),
    ).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Export workspace run" }),
    ).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Open run menu" }),
    ).toBeDisabled();
  });

  it("RunMainPanel expands the composer slot when attachments are pending", () => {
    const baseComposer: WorkspacePromptComposer = {
      prompt: "",
      pendingFiles: [],
      selectedEvidenceScopeId: "",
      selectedEvidenceScopeLabel: "Select scope",
      selectedAgentName: TEST_AGENT_WORKSPACE_RUN.agentName,
      aiRenameSessionEnabled: false,
      aiRenameModel: undefined,
      aiRenameModelAvailable: false,
      setPrompt: jest.fn(),
      setPendingFiles: jest.fn(),
      setSelectedEvidenceScopeId: jest.fn(),
      setSelectedEvidenceScopeLabel: jest.fn(),
      setSelectedAgentName: jest.fn(),
      setAiRenameSessionEnabled: jest.fn(),
      setAiRenameModel: jest.fn(),
      setAiRenameModelAvailable: jest.fn(),
    };

    const { rerender } = render(
      <RunMainPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        promptComposer={baseComposer}
      />,
    );

    expect(screen.getByTestId("workspace-composer-slot")).toHaveClass(
      "h-[144px]",
      "sm:h-[128px]",
    );

    rerender(
      <RunMainPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        promptComposer={{
          ...baseComposer,
          pendingFiles: [
            {
              id: "attachment-1",
              name: "evidence.csv",
              sizeBytes: 24,
              status: "uploaded",
            },
          ],
        }}
      />,
    );

    expect(screen.getByTestId("workspace-composer-slot")).toHaveClass(
      "h-[248px]",
      "sm:h-[232px]",
    );
    expect(screen.getByTestId("workspace-prompt-input")).toBeVisible();
    expect(screen.getByTestId("workspace-prompt-send")).toBeVisible();
    expect(
      within(screen.getByTestId("workspace-composer-footer")).queryByTestId(
        "workspace-attachment-chip",
      ),
    ).not.toBeInTheDocument();
  });

  it("RunMainPanel forwards the shared action disabled state to RunHeader", () => {
    render(
      <RunMainPanel
        actionsDisabled
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={RUN_MESSAGES}
      />,
    );

    expect(
      screen.getByRole("button", { name: "Branch workspace run" }),
    ).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Export workspace run" }),
    ).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Open run menu" }),
    ).toBeDisabled();
  });

  it("RunMainPanel renders persisted run conversation without center workspace tabs", () => {
    render(
      <RunMainPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={RUN_MESSAGES}
      />,
    );

    for (const tabLabel of WORKSPACE_TAB_NAMES) {
      expect(
        screen.queryByRole("tab", { name: tabLabel }),
      ).not.toBeInTheDocument();
    }

    expect(screen.getByText(CONVERSATION_USER_PROMPT)).toBeInTheDocument();
    expect(screen.getByText(CONVERSATION_RESULT_SUMMARY)).toBeInTheDocument();
    expect(screen.getAllByTestId("workspace-message")).toHaveLength(2);
  });

  it("RunMainPanel forwards prompt submissions without response props", async () => {
    const user = userEvent.setup();
    const onSubmitPrompt = jest.fn().mockResolvedValue(true);

    render(
      <RunMainPanel
        agentName="Revenue agent"
        onSubmitPrompt={onSubmitPrompt}
        run={{ ...TEST_AGENT_WORKSPACE_RUN, status: "RUNNING" }}
        theme={workspaceDarkTheme}
        messages={RUN_MESSAGES}
      />,
    );

    await user.type(
      screen.getByRole("textbox", { name: "Continue run prompt" }),
      "Summarize forecast risk",
    );
    await user.click(screen.getByRole("button", { name: "Send ↑" }));

    await waitFor(() =>
      expect(onSubmitPrompt).toHaveBeenCalledWith({
        text: "Summarize forecast risk",
        files: [],
        agentName: "Revenue agent",
      }),
    );
  });

  it.each(["guardrails", "evidence", "trace", "memory", "ops"] as const)(
    "RunMainPanel keeps conversation content rendered when activeTab is %s",
    (activeTab) => {
      render(
        <RunMainPanel
          run={TEST_AGENT_WORKSPACE_RUN}
          theme={workspaceDarkTheme}
          messages={RUN_MESSAGES}
        />,
      );

      expect(screen.getByText(CONVERSATION_USER_PROMPT)).toBeInTheDocument();
      expect(screen.getByText(CONVERSATION_RESULT_SUMMARY)).toBeInTheDocument();
      expect(
        screen.queryByTestId(`main-${activeTab}-panel`),
      ).not.toBeInTheDocument();
    },
  );

  it("renders conversation thread and bottom trace console as separate UI surfaces", () => {
    render(
      <RunMainPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        messages={RUN_MESSAGES}
      />,
    );

    const runDetail = screen.getByTestId("workspace-run-detail");
    const traceConsoleBar = screen.getByTestId("trace-console-bar");

    expect(screen.queryByTestId("main-trace-panel")).not.toBeInTheDocument();
    expect(traceConsoleBar).toBeInTheDocument();
    expect(runDetail).toContainElement(traceConsoleBar);
    expect(screen.getByText(CONVERSATION_USER_PROMPT)).toBeInTheDocument();
    expect(
      within(traceConsoleBar).getByText("Trace Console"),
    ).toBeInTheDocument();
    expect(
      within(traceConsoleBar).queryByText("Main trace lane"),
    ).not.toBeInTheDocument();
  });

  it("renders overview loading and error states from parent-owned section state", () => {
    const onRetry = jest.fn();
    const { rerender } = render(
      <RunInspectorPanel
        activeTab="overview"
        onTabChange={jest.fn()}
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="persisted-run"
        sections={{
          ...buildInspectorSections(),
          overview: {
            isLoading: true,
          },
        }}
        tabDots={{}}
        theme={workspaceDarkTheme}
      />,
    );

    const loadingSection = screen.getByTestId("inspector-section-loading");
    expect(loadingSection).toBeInTheDocument();
    expect(within(loadingSection).getByText("Overview")).toBeInTheDocument();
    expect(screen.queryByText(/current run/i)).not.toBeInTheDocument();

    rerender(
      <RunInspectorPanel
        activeTab="overview"
        onTabChange={jest.fn()}
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="persisted-run"
        sections={{
          ...buildInspectorSections(),
          overview: {
            isLoading: false,
            error: new Error("Run detail failed"),
            onRetry,
          },
        }}
        tabDots={{}}
        theme={workspaceDarkTheme}
      />,
    );

    expect(screen.getByTestId("inspector-section-error")).toBeInTheDocument();
    expect(screen.getByText("Run detail failed")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("renders the local-shell overview copy without run-scoped overview actions", () => {
    const onResolveApproval = jest.fn();
    const runWithApproval: AgentWorkspaceRun = {
      ...TEST_AGENT_WORKSPACE_RUN,
      approval: {
        ...TEST_AGENT_WORKSPACE_RUN.approval,
        id: "approval-local-shell",
        pendingCount: 1,
        title: "Approval required before execution",
      },
    };

    render(
      <RunInspectorPanel
        activeTab="overview"
        onTabChange={jest.fn()}
        run={runWithApproval}
        sessionState="local-shell"
        sections={{
          ...buildInspectorSections(),
          overview: {
            data: runWithApproval,
            isLoading: false,
          },
        }}
        tabDots={{}}
        theme={workspaceDarkTheme}
        actions={{
          approval: {
            onResolve: onResolveApproval,
          },
        }}
      />,
    );

    expect(screen.getByText("Local shell")).toBeInTheDocument();
    expect(
      screen.getByText("Run data will appear after first execution."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/current run/i)).not.toBeInTheDocument();
    expect(screen.queryByText("Blocked / unresolved")).not.toBeInTheDocument();
    expect(screen.queryByText(/Tool choice/i)).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Approve" }),
    ).not.toBeInTheDocument();
    expect(onResolveApproval).not.toHaveBeenCalled();
  });

  it("Inspector panel tabs remain unchanged", () => {
    render(
      <RunInspectorPanel
        activeTab="overview"
        onTabChange={jest.fn()}
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="persisted-run"
        sections={buildInspectorSections()}
        tabDots={{}}
        theme={workspaceDarkTheme}
      />,
    );
    expect(screen.getByRole("tab", { name: "Overview" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Guardrails" })).toBeInTheDocument();
  });

  it("renders normalized inspector states for no session and local shells", () => {
    const { rerender } = render(
      <RunInspectorPanel
        activeTab="guardrails"
        onTabChange={jest.fn()}
        sessionState="none"
        sections={buildInspectorSections()}
        tabDots={{}}
        theme={workspaceDarkTheme}
      />,
    );

    expect(screen.getByText("No session selected")).toBeInTheDocument();
    expect(
      screen.queryByText(INSPECTOR_CONTENT_BY_TAB.guardrails),
    ).not.toBeInTheDocument();

    rerender(
      <RunInspectorPanel
        activeTab="evidence"
        onTabChange={jest.fn()}
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="local-shell"
        sections={buildInspectorSections()}
        tabDots={{}}
        theme={workspaceDarkTheme}
      />,
    );

    expect(
      screen.getByText("Run data will appear after first execution."),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(INSPECTOR_CONTENT_BY_TAB.evidence),
    ).not.toBeInTheDocument();

    rerender(
      <RunInspectorPanel
        activeTab="memory"
        onTabChange={jest.fn()}
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="local-shell"
        sections={buildInspectorSections()}
        tabDots={{}}
        theme={workspaceDarkTheme}
      />,
    );

    expect(
      screen.getByText("Run data will appear after first execution."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Memory ledger")).not.toBeInTheDocument();
  });

  it("keeps inspector tabs while MainPanel has no center tab controls", async () => {
    const user = userEvent.setup();
    render(<SynchronizedWorkspaceHarness />);

    const mainPanel = screen.getByRole("region", { name: "Main panel" });
    const inspectorPanel = screen.getByRole("region", {
      name: "Inspector panel",
    });
    const main = within(mainPanel);
    const inspector = within(inspectorPanel);

    for (const tabLabel of WORKSPACE_TAB_NAMES) {
      expect(
        main.queryByRole("tab", { name: tabLabel }),
      ).not.toBeInTheDocument();
      expect(
        inspector.getByRole("tab", { name: tabLabel }),
      ).toBeInTheDocument();
    }

    expect(inspector.getByRole("tab", { name: "Overview" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(main.getByText(CONVERSATION_USER_PROMPT)).toBeInTheDocument();
    expect(
      inspector.getByText(INSPECTOR_CONTENT_BY_TAB.overview),
    ).toBeInTheDocument();

    await user.click(inspector.getByRole("tab", { name: "Evidence" }));

    expect(inspector.getByRole("tab", { name: "Evidence" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(main.getByText(CONVERSATION_USER_PROMPT)).toBeInTheDocument();
    expect(
      inspector.getByText(INSPECTOR_CONTENT_BY_TAB.evidence),
    ).toBeInTheDocument();
    expect(main.queryByTestId("main-evidence-panel")).not.toBeInTheDocument();
  });

  it("clicking a bottom console tab only changes bottom console content", async () => {
    const user = userEvent.setup();
    render(<SynchronizedWorkspaceHarness />);

    const mainPanel = screen.getByRole("region", { name: "Main panel" });
    const inspectorPanel = screen.getByRole("region", {
      name: "Inspector panel",
    });
    const traceConsoleBar = screen.getByTestId("trace-console-bar");
    const main = within(mainPanel);
    const inspector = within(inspectorPanel);
    const consoleBar = within(traceConsoleBar);

    expect(
      main.queryByRole("tab", { name: "Overview" }),
    ).not.toBeInTheDocument();
    expect(inspector.getByRole("tab", { name: "Overview" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(consoleBar.getByText("planner_agent")).toBeInTheDocument();

    await user.click(
      consoleBar.getByRole("button", { name: "Open Raw events tab" }),
    );

    expect(
      consoleBar.getByText("Execution plan finalized"),
    ).toBeInTheDocument();
    expect(consoleBar.queryByText("planner_agent")).not.toBeInTheDocument();
    expect(
      main.queryByRole("tab", { name: "Overview" }),
    ).not.toBeInTheDocument();
    expect(main.getByText(CONVERSATION_USER_PROMPT)).toBeInTheDocument();
    expect(inspector.getByRole("tab", { name: "Overview" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("clicking a bottom console tab does not change the inspector active tab", async () => {
    const user = userEvent.setup();
    render(<SynchronizedWorkspaceHarness />);

    const inspectorPanel = screen.getByRole("region", {
      name: "Inspector panel",
    });
    const traceConsoleBar = screen.getByTestId("trace-console-bar");
    const inspector = within(inspectorPanel);
    const consoleBar = within(traceConsoleBar);

    await user.click(inspector.getByRole("tab", { name: "Evidence" }));
    expect(inspector.getByRole("tab", { name: "Evidence" })).toHaveAttribute(
      "aria-selected",
      "true",
    );

    await user.click(
      consoleBar.getByRole("button", { name: "Open Guardrails tab" }),
    );

    expect(consoleBar.getByText("Prompt injection scan")).toBeInTheDocument();
    expect(inspector.getByRole("tab", { name: "Evidence" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(
      inspector.getByText(INSPECTOR_CONTENT_BY_TAB.evidence),
    ).toBeInTheDocument();
  });

  it("clicking the bottom Guardrails tab does not change the main Overview tab", async () => {
    const user = userEvent.setup();
    render(<SynchronizedWorkspaceHarness />);

    const mainPanel = screen.getByRole("region", { name: "Main panel" });
    const traceConsoleBar = screen.getByTestId("trace-console-bar");
    const main = within(mainPanel);
    const consoleBar = within(traceConsoleBar);

    expect(
      main.queryByRole("tab", { name: "Overview" }),
    ).not.toBeInTheDocument();
    expect(main.getByText(CONVERSATION_USER_PROMPT)).toBeInTheDocument();

    await user.click(
      consoleBar.getByRole("button", { name: "Open Guardrails tab" }),
    );

    expect(consoleBar.getByText("Policy: warehouse_scope")).toBeInTheDocument();
    expect(
      main.queryByRole("tab", { name: "Overview" }),
    ).not.toBeInTheDocument();
    expect(main.getByText(CONVERSATION_USER_PROMPT)).toBeInTheDocument();
    expect(main.queryByTestId("main-guardrails-panel")).not.toBeInTheDocument();
  });

  it("bottom Guardrails console content stays separate from MainPanel conversation", async () => {
    const user = userEvent.setup();
    render(<SynchronizedWorkspaceHarness />);

    const mainPanel = screen.getByRole("region", { name: "Main panel" });
    const traceConsoleBar = screen.getByTestId("trace-console-bar");
    const main = within(mainPanel);
    const consoleBar = within(traceConsoleBar);

    expect(
      main.queryByRole("tab", { name: "Guardrails" }),
    ).not.toBeInTheDocument();
    expect(main.getByText(CONVERSATION_USER_PROMPT)).toBeInTheDocument();
    expect(main.queryByTestId("main-guardrails-panel")).not.toBeInTheDocument();
    expect(
      consoleBar.queryByTestId("trace-guardrails-loading"),
    ).not.toBeInTheDocument();
    expect(
      consoleBar.queryByText("Policy: warehouse_scope"),
    ).not.toBeInTheDocument();

    await user.click(
      consoleBar.getByRole("button", { name: "Open Guardrails tab" }),
    );

    expect(
      main.queryByRole("tab", { name: "Guardrails" }),
    ).not.toBeInTheDocument();
    expect(main.getByText(CONVERSATION_USER_PROMPT)).toBeInTheDocument();
    expect(main.queryByTestId("main-guardrails-panel")).not.toBeInTheDocument();
    expect(consoleBar.getByText("Policy: warehouse_scope")).toBeInTheDocument();
  });

  it("keeps the trace console collapsed after switching bottom console tabs", async () => {
    const user = userEvent.setup();
    render(<SynchronizedWorkspaceHarness />);

    const traceConsoleBar = screen.getByTestId("trace-console-bar");
    const consoleBar = within(traceConsoleBar);

    await user.click(
      consoleBar.getByRole("button", { name: "Collapse trace console" }),
    );
    expect(
      consoleBar.getByRole("button", { name: "Expand trace console" }),
    ).toBeInTheDocument();
    expect(traceConsoleBar.parentElement).toHaveStyle({ height: "56px" });

    await user.click(
      consoleBar.getByRole("button", { name: "Open Raw events tab" }),
    );

    expect(
      consoleBar.getByRole("button", { name: "Expand trace console" }),
    ).toBeInTheDocument();
    expect(traceConsoleBar.parentElement).toHaveStyle({ height: "56px" });
    expect(
      consoleBar.queryByText("Execution plan finalized"),
    ).not.toBeInTheDocument();

    await user.click(
      consoleBar.getByRole("button", { name: "Expand trace console" }),
    );
    expect(
      consoleBar.getByText("Execution plan finalized"),
    ).toBeInTheDocument();
  });

  it("updates trace height while expanded and hides the resize handle when collapsed", async () => {
    const user = userEvent.setup();
    render(<SynchronizedWorkspaceHarness />);

    const traceConsoleBar = screen.getByTestId("trace-console-bar");
    const resizeHandle = screen.getByRole("separator", {
      name: "Resize trace console",
    });

    fireEvent(
      resizeHandle,
      new MouseEvent("pointerdown", { bubbles: true, clientY: 300 }),
    );
    fireEvent(
      document,
      new MouseEvent("pointermove", { bubbles: true, clientY: 250 }),
    );
    fireEvent(document, new MouseEvent("pointerup", { bubbles: true }));

    expect(traceConsoleBar.parentElement).toHaveStyle({ height: "310px" });

    await user.click(
      within(traceConsoleBar).getByRole("button", {
        name: "Collapse trace console",
      }),
    );

    expect(traceConsoleBar.parentElement).toHaveStyle({ height: "56px" });
    expect(
      screen.queryByRole("separator", { name: "Resize trace console" }),
    ).not.toBeInTheDocument();
  });

  it("preserves trace console collapsed state and resized height across streamed run updates", async () => {
    const user = userEvent.setup();

    render(<StreamingRunMainPanelHarness />);

    await user.click(screen.getByRole("button", { name: "Set trace height" }));
    expect(screen.getByTestId("trace-console-bar").parentElement).toHaveStyle({
      height: "312px",
    });

    await user.click(
      screen.getByRole("button", { name: "Collapse trace console" }),
    );
    expect(
      screen.getByRole("button", { name: "Expand trace console" }),
    ).toBeInTheDocument();
    expect(screen.getByTestId("trace-console-bar").parentElement).toHaveStyle({
      height: "56px",
    });

    await user.click(
      screen.getByRole("button", { name: "Dispatch mocked stream event" }),
    );

    expect(
      screen.getByRole("button", { name: "Expand trace console" }),
    ).toBeInTheDocument();
    expect(screen.getByTestId("trace-console-bar").parentElement).toHaveStyle({
      height: "56px",
    });

    await user.click(
      screen.getByRole("button", { name: "Expand trace console" }),
    );
    expect(screen.getByTestId("trace-console-bar").parentElement).toHaveStyle({
      height: "312px",
    });

    await user.click(
      screen.getByRole("button", { name: "Open Raw events tab" }),
    );
    expect(
      screen.getByText("Streamed trace event preserved panel state"),
    ).toBeInTheDocument();
  });

  it("preserves the empty local-session composer without run header or workspace tabs", () => {
    render(<RunMainPanel theme={workspaceDarkTheme} />);

    expect(
      screen.queryByRole("heading", { name: TEST_AGENT_WORKSPACE_RUN.title }),
    ).not.toBeInTheDocument();
    for (const tabLabel of WORKSPACE_TAB_NAMES) {
      expect(
        screen.queryByRole("tab", { name: tabLabel }),
      ).not.toBeInTheDocument();
    }
    expect(screen.getByText("Local session")).toBeInTheDocument();
    expect(screen.getByText("Default Session")).toBeInTheDocument();
    expect(screen.getByTestId("workspace-prompt-input")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Open composer tools" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Entry")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Branch workspace run" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Export workspace run" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Open run menu" }),
    ).not.toBeInTheDocument();
  });
});
