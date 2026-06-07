import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MOCK_AGENT_WORKSPACE_RUN } from "../__fixtures__/agentWorkspaceRunFixtures";
import { RunInspectorPanel } from "../components/RunInspectorPanel";
import { TraceConsoleBar } from "../components/TraceConsoleBar";
import { TraceConsoleHeader } from "../components/TraceConsoleHeader";
import { TraceGuardrailsView } from "../components/TraceGuardrailsView";
import { TraceRawEvents } from "../components/TraceRawEvents";
import { TraceRetriesView } from "../components/TraceRetriesView";
import { TraceTimeline } from "../components/TraceTimeline";
import { workspaceDarkTheme } from "../theme";

describe("TraceConsoleHeader", () => {
  it("renders controls, tabs, and stats", async () => {
    const user = userEvent.setup();
    const onTabChange = jest.fn();

    render(
      <TraceConsoleHeader
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        activeTab="timeline"
        collapsed={false}
        onTabChange={onTabChange}
        onToggleCollapsed={jest.fn()}
      />,
    );

    expect(
      screen.getByRole("button", { name: "Collapse trace console" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Trace Console")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Open Timeline tab" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Open Raw events tab" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Open Guardrails tab" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Open Retries / latency tab" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/retries/)).toBeInTheDocument();
    expect(screen.getByText(/spike/)).toBeInTheDocument();
    expect(screen.getByText(/128 events/)).toBeInTheDocument();
    expect(screen.getByText(/budget/i)).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: "Open Raw events tab" }),
    );
    expect(onTabChange).toHaveBeenCalledWith("raw");
  });
});

describe("TraceConsoleBar", () => {
  it("supports collapsed and expanded tab content", async () => {
    const user = userEvent.setup();
    render(
      <TraceConsoleBar
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        defaultTab="timeline"
      />,
    );

    expect(screen.getByText("planner_agent")).toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: "Collapse trace console" }),
    );
    expect(screen.queryByText("planner_agent")).not.toBeInTheDocument();
  });

  it("uses the controlled active tab from the parent", () => {
    const { rerender } = render(
      <TraceConsoleBar
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        activeTab="raw"
        onTraceTabChange={jest.fn()}
      />,
    );

    expect(screen.getByText("Execution plan finalized")).toBeInTheDocument();
    expect(screen.queryByText("Prompt injection scan")).not.toBeInTheDocument();

    rerender(
      <TraceConsoleBar
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        activeTab="guardrails"
        onTraceTabChange={jest.fn()}
      />,
    );

    expect(screen.getByText("Prompt injection scan")).toBeInTheDocument();
    expect(
      screen.queryByText("Execution plan finalized"),
    ).not.toBeInTheDocument();
  });

  it("passes raw events request state only to the raw tab content", async () => {
    const user = userEvent.setup();
    const onRetryRawEvents = jest.fn();
    const { rerender } = render(
      <TraceConsoleBar
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        activeTab="timeline"
        rawEventsLoading
        rawEventsError={new Error("Raw events query failed")}
        onRetryRawEvents={onRetryRawEvents}
      />,
    );

    expect(screen.getByText("planner_agent")).toBeInTheDocument();
    expect(
      screen.queryByTestId("trace-raw-events-loading"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText("Raw events query failed"),
    ).not.toBeInTheDocument();

    rerender(
      <TraceConsoleBar
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        activeTab="raw"
        rawEventsLoading
        onRetryRawEvents={onRetryRawEvents}
      />,
    );

    expect(screen.getByTestId("trace-raw-events-loading")).toBeInTheDocument();

    rerender(
      <TraceConsoleBar
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        activeTab="raw"
        rawEventsError={new Error("Raw events query failed")}
        onRetryRawEvents={onRetryRawEvents}
      />,
    );

    expect(screen.getByText("Raw events query failed")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRetryRawEvents).toHaveBeenCalledTimes(1);
  });

  it("uses fallback tabs when no trace tabs are provided", () => {
    render(
      <TraceConsoleBar
        run={{
          ...MOCK_AGENT_WORKSPACE_RUN,
          trace: { ...MOCK_AGENT_WORKSPACE_RUN.trace, tabs: [] },
        }}
        theme={workspaceDarkTheme}
      />,
    );

    expect(
      screen.getByRole("button", { name: "Open Timeline tab" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Open Raw events tab" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Open Guardrails tab" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Open Retries / latency tab" }),
    ).toBeInTheDocument();
  });
});

describe("trace views", () => {
  it("renders timeline lanes, axis labels, and segments", () => {
    render(
      <TraceTimeline
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
      />,
    );
    expect(screen.getByText("planner_agent")).toBeInTheDocument();
    expect(screen.getByText("14:22:01")).toBeInTheDocument();
    expect(screen.getByText("now")).toBeInTheDocument();
  });

  it("raw events renders timestamp, type, message, and status rows", () => {
    render(
      <TraceRawEvents
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
      />,
    );

    expect(screen.getByText("time")).toBeInTheDocument();
    expect(screen.getByText("event")).toBeInTheDocument();
    expect(screen.getByText("detail")).toBeInTheDocument();
    expect(screen.getByText("status")).toBeInTheDocument();

    const planRow = screen.getByText("Execution plan finalized").closest("tr");
    expect(planRow).not.toBeNull();
    expect(within(planRow!).getByText("14:22:06")).toBeInTheDocument();
    expect(within(planRow!).getByText("lane-planner")).toBeInTheDocument();
    expect(within(planRow!).getByText("ok")).toHaveStyle({
      color: workspaceDarkTheme.success,
    });
  });

  it("raw events maps warning and error levels to matching badges", () => {
    render(
      <TraceRawEvents
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
      />,
    );

    const warningRow = screen
      .getByText("Tone drift detected; soft rewrite triggered")
      .closest("tr");
    const errorRow = screen
      .getByText("Post blocked awaiting approval checkpoint")
      .closest("tr");

    expect(warningRow).not.toBeNull();
    expect(errorRow).not.toBeNull();
    expect(within(warningRow!).getByText("warning")).toHaveStyle({
      color: workspaceDarkTheme.warning,
    });
    expect(within(errorRow!).getByText("error")).toHaveStyle({
      color: workspaceDarkTheme.error,
    });
  });

  it("raw events renders empty state when no events are available", () => {
    render(
      <TraceRawEvents
        run={{ ...MOCK_AGENT_WORKSPACE_RUN, traceEvents: [] }}
        theme={workspaceDarkTheme}
      />,
    );

    expect(screen.getByTestId("trace-raw-events-empty")).toBeInTheDocument();
    expect(screen.getByText("No raw events available.")).toBeInTheDocument();
  });

  it("raw events renders loading state", () => {
    render(
      <TraceRawEvents
        run={{ ...MOCK_AGENT_WORKSPACE_RUN, traceEvents: [] }}
        theme={workspaceDarkTheme}
        isLoading
      />,
    );

    expect(screen.getByTestId("trace-raw-events-loading")).toBeInTheDocument();
    expect(screen.getByText("Loading raw events...")).toBeInTheDocument();
  });

  it("raw events renders error state and calls retry", async () => {
    const user = userEvent.setup();
    const retry = jest.fn();

    render(
      <TraceRawEvents
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        error={new Error("Raw event API failed")}
        onRetry={retry}
      />,
    );

    expect(screen.getByTestId("trace-raw-events-error")).toBeInTheDocument();
    expect(screen.getByText("Raw event API failed")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it("guardrails and retries render cards and empty state", () => {
    render(
      <TraceGuardrailsView
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
      />,
    );
    expect(screen.getByText("Status")).toBeInTheDocument();
    expect(screen.getByText("Passed")).toBeInTheDocument();
    expect(screen.getByText("Total")).toBeInTheDocument();
    expect(screen.getByText("Warnings/Failures")).toBeInTheDocument();
    expect(screen.getByText("13")).toBeInTheDocument();
    expect(screen.getByText("14")).toBeInTheDocument();
    expect(screen.getByText("2")).toBeInTheDocument();
    expect(screen.getByText("Prompt injection scan")).toBeInTheDocument();
    expect(screen.getByText("grev-1")).toBeInTheDocument();

    render(
      <TraceRetriesView
        run={{ ...MOCK_AGENT_WORKSPACE_RUN, latencySamples: [] }}
        theme={workspaceDarkTheme}
      />,
    );
    expect(
      screen.getByText("No latency samples available."),
    ).toBeInTheDocument();
    expect(screen.getByText("p50")).toBeInTheDocument();
    expect(screen.getByText("p95")).toBeInTheDocument();
    expect(screen.getByText("max")).toBeInTheDocument();
    expect(screen.getByText("retries")).toBeInTheDocument();
  });

  it("guardrails renders the exact empty state when no guardrail data exists", () => {
    render(
      <TraceGuardrailsView
        run={{
          ...MOCK_AGENT_WORKSPACE_RUN,
          guardrails: {
            passed: Number.NaN,
            total: Number.NaN,
            status: "warning",
          },
          guardrailChecks: [],
          guardrailEvents: [],
        }}
        theme={workspaceDarkTheme}
      />,
    );

    expect(
      screen.getByText("No guardrail checks or events recorded."),
    ).toBeInTheDocument();
  });
});

describe("RunInspectorPanel", () => {
  it("switches tabs and renders compact tool card", async () => {
    const user = userEvent.setup();
    const onTabChange = jest.fn();
    render(
      <RunInspectorPanel
        run={MOCK_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        activeTab="overview"
        onTabChange={onTabChange}
      />,
    );

    expect(screen.getByText("Current run")).toBeInTheDocument();
    expect(
      screen.getByTestId("tool-choice-layout-compact"),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Guardrails" }));
    expect(onTabChange).toHaveBeenCalledWith("guardrails");
  });
});
