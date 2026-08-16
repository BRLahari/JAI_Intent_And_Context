import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { TEST_AGENT_WORKSPACE_RUN } from "../__fixtures__/agentWorkspaceRunFixtures";
import {
  TEST_TRACE_HANDOFF_ITEMS,
  TEST_TRACE_TIMELINE_ITEMS,
} from "../__fixtures__/diagnosticFixtures";
import { InspectorTabs } from "../components/InspectorTabs";
import { RunInspectorPanel } from "../components/RunInspectorPanel";
import { TraceConsoleBar } from "../components/TraceConsoleBar";
import { TraceConsoleHeader } from "../components/TraceConsoleHeader";
import { TraceGuardrailsView } from "../components/TraceGuardrailsView";
import { TraceRawEvents } from "../components/TraceRawEvents";
import { TraceRetriesView } from "../components/TraceRetriesView";
import { TraceSummarySection } from "../components/TraceSummarySection";
import { TraceTimeline } from "../components/TraceTimeline";
import { workspaceDarkTheme } from "../theme";
import type { InspectorSectionMap, WorkspaceTab } from "../types";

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

describe("TraceConsoleHeader", () => {
  it("renders controls, tabs, and stats", async () => {
    const user = userEvent.setup();
    const onTabChange = jest.fn();

    render(
      <TraceConsoleHeader
        run={TEST_AGENT_WORKSPACE_RUN}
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
        run={TEST_AGENT_WORKSPACE_RUN}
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
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        activeTab="raw"
        onTraceTabChange={jest.fn()}
      />,
    );

    expect(screen.getByText("Execution plan finalized")).toBeInTheDocument();
    expect(
      screen.queryByText("Policy: warehouse_scope"),
    ).not.toBeInTheDocument();

    rerender(
      <TraceConsoleBar
        run={TEST_AGENT_WORKSPACE_RUN}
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
        run={TEST_AGENT_WORKSPACE_RUN}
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
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        activeTab="raw"
        rawEventsLoading
        onRetryRawEvents={onRetryRawEvents}
      />,
    );

    expect(screen.getByTestId("trace-raw-events-loading")).toBeInTheDocument();

    rerender(
      <TraceConsoleBar
        run={TEST_AGENT_WORKSPACE_RUN}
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
          ...TEST_AGENT_WORKSPACE_RUN,
          trace: { ...TEST_AGENT_WORKSPACE_RUN.trace, tabs: [] },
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
        run={TEST_AGENT_WORKSPACE_RUN}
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
        run={TEST_AGENT_WORKSPACE_RUN}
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
        run={TEST_AGENT_WORKSPACE_RUN}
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
        run={{ ...TEST_AGENT_WORKSPACE_RUN, traceEvents: [] }}
        theme={workspaceDarkTheme}
      />,
    );

    expect(screen.getByTestId("trace-raw-events-empty")).toBeInTheDocument();
    expect(screen.getByText("No raw events available.")).toBeInTheDocument();
  });

  it("raw events renders loading state", () => {
    render(
      <TraceRawEvents
        run={{ ...TEST_AGENT_WORKSPACE_RUN, traceEvents: [] }}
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
        run={TEST_AGENT_WORKSPACE_RUN}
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

  it("guardrails summary cards display passed, total, and status", () => {
    render(
      <TraceGuardrailsView
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
      />,
    );

    expect(screen.getByText("Status")).toBeInTheDocument();
    expect(screen.getByText("Passed")).toBeInTheDocument();
    expect(screen.getByText("Total")).toBeInTheDocument();
    expect(screen.getByText("Warnings/Failures")).toBeInTheDocument();
    expect(screen.getAllByText("warning")[0]).toHaveStyle({
      color: workspaceDarkTheme.warning,
    });
    expect(screen.getByText("13")).toBeInTheDocument();
    expect(screen.getByText("14")).toBeInTheDocument();
  });

  it("guardrails check rows display name, status, and detail", () => {
    render(
      <TraceGuardrailsView
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
      />,
    );

    const checkCard = screen.getByText("Policy: warehouse_scope").parentElement
      ?.parentElement?.parentElement;
    expect(checkCard).not.toBeNull();
    expect(within(checkCard!).getByText("pass")).toHaveStyle({
      color: workspaceDarkTheme.success,
    });
    expect(
      within(checkCard!).getByText("finance_curated only"),
    ).toBeInTheDocument();
  });

  it("guardrails event rows display timestamp, checkId, status, and message", () => {
    render(
      <TraceGuardrailsView
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
      />,
    );

    const eventCard = screen
      .getByText("Informal phrase flagged in paragraph 2")
      .closest("div");
    expect(eventCard).not.toBeNull();
    expect(within(eventCard!).getByText("14:22:24")).toBeInTheDocument();
    expect(within(eventCard!).getByText("check-tone")).toBeInTheDocument();
    expect(within(eventCard!).getByText("warning")).toHaveStyle({
      color: workspaceDarkTheme.warning,
    });
  });

  it("guardrails maps warn, warning, and failed statuses to matching badge styles", () => {
    render(
      <TraceGuardrailsView
        run={{
          ...TEST_AGENT_WORKSPACE_RUN,
          guardrails: { passed: 1, total: 3, status: "failed" },
          guardrailChecks: [
            {
              id: "check-warn",
              name: "Warn shorthand check",
              status: "warn",
              detail: "Warn shorthand detail",
            },
            {
              id: "check-warning",
              name: "Warning check",
              status: "warning",
              detail: "Warning detail",
            },
            {
              id: "check-failed",
              name: "Failed check",
              status: "failed",
              detail: "Failed detail",
            },
          ],
          guardrailEvents: [],
        }}
        theme={workspaceDarkTheme}
      />,
    );

    expect(screen.getByText("warn")).toHaveStyle({
      color: workspaceDarkTheme.warning,
      backgroundColor: workspaceDarkTheme.surfaceWarning,
    });
    expect(screen.getAllByText("warning")[0]).toHaveStyle({
      color: workspaceDarkTheme.warning,
      backgroundColor: workspaceDarkTheme.surfaceWarning,
    });
    expect(screen.getAllByText("failed")[0]).toHaveStyle({
      color: workspaceDarkTheme.error,
      backgroundColor: workspaceDarkTheme.surfaceError,
    });
  });

  it("guardrails renders the exact empty state when no guardrail data exists", () => {
    render(
      <TraceGuardrailsView
        run={{
          ...TEST_AGENT_WORKSPACE_RUN,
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

  it("guardrails renders loading state", () => {
    render(
      <TraceGuardrailsView
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        isLoading
      />,
    );

    expect(screen.getByTestId("trace-guardrails-loading")).toBeInTheDocument();
    expect(screen.getByText("Loading guardrails...")).toBeInTheDocument();
  });

  it("guardrails renders error state and calls retry", async () => {
    const user = userEvent.setup();
    const retry = jest.fn();

    render(
      <TraceGuardrailsView
        run={TEST_AGENT_WORKSPACE_RUN}
        theme={workspaceDarkTheme}
        error={new Error("Guardrail API failed")}
        onRetry={retry}
      />,
    );

    expect(screen.getByTestId("trace-guardrails-error")).toBeInTheDocument();
    expect(screen.getByText("Guardrail API failed")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it("retries renders latency samples and aggregate cards", () => {
    render(
      <TraceRetriesView
        run={{
          ...TEST_AGENT_WORKSPACE_RUN,
          latencySamples: [
            { timestamp: "15:01:00", p50Ms: 120, p95Ms: 240 },
            { timestamp: "15:01:10", p50Ms: 140, p95Ms: 320 },
          ],
          trace: { ...TEST_AGENT_WORKSPACE_RUN.trace, retryGroups: [] },
        }}
        theme={workspaceDarkTheme}
      />,
    );

    expect(screen.getByText("15:01:00")).toBeInTheDocument();
    expect(screen.getByText("240ms")).toBeInTheDocument();
    expect(screen.getByText("15:01:10")).toBeInTheDocument();
    expect(screen.getByText("320ms")).toBeInTheDocument();
  });

  it("retries calculate p50, p95, and max from multiple latency samples", () => {
    render(
      <TraceRetriesView
        run={{
          ...TEST_AGENT_WORKSPACE_RUN,
          latencySamples: [
            { timestamp: "15:02:00", p50Ms: 100, p95Ms: 300 },
            { timestamp: "15:02:10", p50Ms: 200, p95Ms: 500 },
            { timestamp: "15:02:20", p50Ms: 150, p95Ms: 900 },
          ],
          trace: { ...TEST_AGENT_WORKSPACE_RUN.trace, retryGroups: [] },
        }}
        theme={workspaceDarkTheme}
      />,
    );

    expect(screen.getByText("150 ms")).toBeInTheDocument();
    expect(screen.getByText("567 ms")).toBeInTheDocument();
    expect(screen.getByText("900 ms")).toBeInTheDocument();
  });

  it("retries display zero latency aggregates and retry count for the combined empty state", () => {
    render(
      <TraceRetriesView
        run={{
          ...TEST_AGENT_WORKSPACE_RUN,
          metrics: { ...TEST_AGENT_WORKSPACE_RUN.metrics, retryCount: 9 },
          latencySamples: [],
          trace: { ...TEST_AGENT_WORKSPACE_RUN.trace, retryGroups: [] },
        }}
        theme={workspaceDarkTheme}
      />,
    );

    expect(
      screen.getByText("No retry groups returned by trace endpoint."),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("No latency samples available."),
    ).not.toBeInTheDocument();

    const p50Card = screen.getByText("p50").closest("div");
    const p95Card = screen.getByText("p95").closest("div");
    const maxCard = screen.getByText("max").closest("div");
    const retriesCard = screen.getByText("retries").closest("div");
    expect(p50Card).not.toBeNull();
    expect(p95Card).not.toBeNull();
    expect(maxCard).not.toBeNull();
    expect(retriesCard).not.toBeNull();
    expect(within(p50Card!).getByText("0 ms")).toBeInTheDocument();
    expect(within(p95Card!).getByText("0 ms")).toBeInTheDocument();
    expect(within(maxCard!).getByText("0 ms")).toBeInTheDocument();
    expect(within(retriesCard!).getByText("9")).toBeInTheDocument();
  });

  it("retries render retry-group empty state and latency aggregates when only latency samples exist", () => {
    render(
      <TraceRetriesView
        run={{
          ...TEST_AGENT_WORKSPACE_RUN,
          latencySamples: [
            { timestamp: "15:03:00", p50Ms: 110, p95Ms: 220 },
            { timestamp: "15:03:10", p50Ms: 130, p95Ms: 260 },
          ],
          trace: { ...TEST_AGENT_WORKSPACE_RUN.trace, retryGroups: [] },
        }}
        theme={workspaceDarkTheme}
      />,
    );

    expect(screen.getByText("15:03:00")).toBeInTheDocument();
    expect(screen.getByText("220ms")).toBeInTheDocument();
    expect(screen.getByText("15:03:10")).toBeInTheDocument();
    expect(screen.getByText("260ms")).toBeInTheDocument();
    expect(screen.getByText("120 ms")).toBeInTheDocument();
    expect(screen.getByText("240 ms")).toBeInTheDocument();
    expect(screen.getByText("260 ms")).toBeInTheDocument();
    expect(
      screen.getByText("No retry groups returned by trace endpoint."),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("No latency samples available."),
    ).not.toBeInTheDocument();
  });

  it("retries render latency empty state and retry group details when only retry groups exist", () => {
    render(
      <TraceRetriesView
        run={{
          ...TEST_AGENT_WORKSPACE_RUN,
          latencySamples: [],
          trace: {
            ...TEST_AGENT_WORKSPACE_RUN.trace,
            retryGroups: [
              {
                id: "retry-group-only",
                label: "validator retries",
                reason: "schema mismatch",
                count: 2,
                eventCount: 5,
              },
            ],
          },
        }}
        theme={workspaceDarkTheme}
      />,
    );

    expect(
      screen.getByText("No latency samples available."),
    ).toBeInTheDocument();
    expect(screen.getByText("validator retries")).toBeInTheDocument();
    expect(screen.getByText("schema mismatch")).toBeInTheDocument();
    expect(screen.getByText("count")).toBeInTheDocument();
    expect(screen.getByText("2")).toBeInTheDocument();
    expect(screen.getByText("events")).toBeInTheDocument();
    expect(screen.getByText("5")).toBeInTheDocument();
    expect(
      screen.queryByText("No retry groups returned by trace endpoint."),
    ).not.toBeInTheDocument();
  });
});

describe("TraceSummarySection", () => {
  // These cases assert the raw technical surface, which now sits behind the
  // Technical toggle; the default view is the plain-language summary.
  const renderTraceSummarySection = (
    overrides: {
      summary?: Parameters<typeof TraceSummarySection>[0]["summarySection"];
      detail?: Parameters<typeof TraceSummarySection>[0]["detailSection"];
      defaultView?: Parameters<typeof TraceSummarySection>[0]["defaultView"];
    } = {},
  ) =>
    render(
      <TraceSummarySection
        summarySection={
          overrides.summary ?? {
            data: { timeline: [], handoffRows: [] },
            isLoading: false,
          }
        }
        detailSection={
          overrides.detail ?? {
            data: { rawEvents: [], retryGroups: [] },
            isLoading: false,
          }
        }
        theme={workspaceDarkTheme}
        defaultView={overrides.defaultView ?? "technical"}
      />,
    );

  describe("plain-language summary view", () => {
    const RUN_TIMELINE = [
      {
        id: "e1",
        tone: "blue" as const,
        time: "2026-08-05T14:46:06.314032+00:00",
        title: "session.promoted",
        detail: "Workspace session promoted to a run",
        eventType: "session.promoted",
      },
      {
        id: "e2",
        tone: "blue" as const,
        time: "2026-08-05T14:46:07.259422+00:00",
        title: "workspace.build.started",
        detail: "Workspace build job started",
        eventType: "workspace.build.started",
      },
      {
        id: "e3",
        tone: "blue" as const,
        time: "2026-08-05T14:46:08.809097+00:00",
        title: "trace.event.created",
        detail: "vertex_output_not_chat_visible",
        eventType: "trace.event.created",
      },
      {
        id: "e4",
        tone: "blue" as const,
        time: "2026-08-05T14:46:22.963903+00:00",
        title: "trace.event.created",
        detail: "Build add_message partial agent step captured as trace",
        eventType: "trace.event.created",
      },
    ];

    const renderSummaryView = () =>
      render(
        <TraceSummarySection
          summarySection={{
            data: { timeline: RUN_TIMELINE, handoffRows: [] },
            isLoading: false,
          }}
          detailSection={{
            data: { rawEvents: [], retryGroups: [] },
            isLoading: false,
          }}
          theme={workspaceDarkTheme}
        />,
      );

    it("opens on the plain-language view and hides raw event names", () => {
      renderSummaryView();

      expect(screen.getByTestId("trace-activity")).toBeInTheDocument();
      expect(screen.getByText("Request received")).toBeInTheDocument();
      expect(screen.getByText("Started working")).toBeInTheDocument();
      expect(
        screen.getByText("Working through the request"),
      ).toBeInTheDocument();
      expect(screen.queryByText("trace.event.created")).not.toBeInTheDocument();
      expect(
        screen.queryByText("vertex_output_not_chat_visible"),
      ).not.toBeInTheDocument();
    });

    it("collapses repeated internal events into one counted step", () => {
      renderSummaryView();

      expect(screen.getAllByTestId("trace-activity-step")).toHaveLength(3);
      expect(screen.getByText(/2 steps/)).toBeInTheDocument();
    });

    it("reveals the underlying raw events when a step is expanded", async () => {
      const user = userEvent.setup();
      renderSummaryView();

      expect(
        screen.queryByText(/vertex_output_not_chat_visible/),
      ).not.toBeInTheDocument();

      await user.click(
        screen.getAllByTestId("trace-activity-step-toggle").at(-1)!,
      );

      expect(
        screen.getByText(/vertex_output_not_chat_visible/),
      ).toBeInTheDocument();
    });

    it("switches to the raw technical view on demand", async () => {
      const user = userEvent.setup();
      renderSummaryView();

      await user.click(screen.getByRole("button", { name: "Technical" }));

      expect(screen.queryByTestId("trace-activity")).not.toBeInTheDocument();
      expect(screen.getByText("Trace · stage timeline")).toBeInTheDocument();
      expect(screen.getAllByText("trace.event.created").length).toBeGreaterThan(
        0,
      );
    });

    it("renders an explicit empty state when the run has no events", () => {
      render(
        <TraceSummarySection
          summarySection={{
            data: { timeline: [], handoffRows: [] },
            isLoading: false,
          }}
          detailSection={{
            data: { rawEvents: [], retryGroups: [] },
            isLoading: false,
          }}
          theme={workspaceDarkTheme}
        />,
      );

      expect(screen.getByTestId("trace-activity-empty")).toBeInTheDocument();
    });
  });

  it("renders exactly the summary API timeline rows instead of fallback detail raw events", () => {
    renderTraceSummarySection({
      summary: {
        data: {
          timeline: [
            {
              id: "summary-api-timeline-1",
              tone: "green",
              time: "15:10:01",
              title: "Summary API timeline row",
              detail: "Summary API timeline detail",
            },
            {
              id: "summary-api-timeline-2",
              tone: "blue",
              time: "15:10:02",
              title: "Summary API timeline row two",
              detail: "Summary API timeline detail two",
            },
          ],
          handoffRows: [],
        },
        isLoading: false,
      },
      detail: {
        data: {
          rawEvents: [
            {
              id: "raw-fallback-event-1",
              timestamp: "15:09:59",
              laneId: "detail.raw",
              level: "info",
              message: "Detail raw fallback should be hidden",
            },
          ],
          retryGroups: [],
        },
        isLoading: false,
      },
    });

    expect(screen.getByText("Summary API timeline row")).toBeInTheDocument();
    expect(screen.getByText("Summary API timeline detail")).toBeInTheDocument();
    expect(
      screen.getByText("Summary API timeline row two"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Summary API timeline detail two"),
    ).toBeInTheDocument();
    expect(screen.queryAllByText(/Summary API timeline row/)).toHaveLength(2);
    expect(
      screen.queryByText("Detail raw fallback should be hidden"),
    ).not.toBeInTheDocument();
  });

  it("falls back from an empty summary timeline to detail raw events", () => {
    renderTraceSummarySection({
      summary: { data: { timeline: [], handoffRows: [] }, isLoading: false },
      detail: {
        data: {
          rawEvents: [
            {
              id: "raw-fallback-warning",
              timestamp: "15:12:00",
              laneId: "guardrail.warning",
              level: "warning",
              message: "Warning raw event fallback detail",
            },
          ],
          retryGroups: [],
        },
        isLoading: false,
      },
    });

    expect(screen.getByText("15:12:00")).toBeInTheDocument();
    expect(screen.getByText("guardrail.warning")).toBeInTheDocument();
    expect(
      screen.getByText("Warning raw event fallback detail"),
    ).toBeInTheDocument();
  });

  it("renders an explicit empty state without placeholder rows for empty API trace data", () => {
    renderTraceSummarySection({
      summary: { data: { timeline: [], handoffRows: [] }, isLoading: false },
      detail: { data: { rawEvents: [], retryGroups: [] }, isLoading: false },
    });

    expect(screen.getByText("No trace events recorded.")).toBeInTheDocument();
    expect(screen.queryByText("Trace event")).not.toBeInTheDocument();
    expect(screen.queryByText("Untitled trace item")).not.toBeInTheDocument();
  });

  it("does not create fallback timeline rows for raw events without displayable content", () => {
    renderTraceSummarySection({
      summary: { data: { timeline: [], handoffRows: [] }, isLoading: false },
      detail: {
        data: {
          rawEvents: [
            {
              id: "raw-event-without-displayable-content",
              timestamp: "",
              laneId: "",
              level: "info",
              message: "",
            },
          ],
          retryGroups: [],
        },
        isLoading: false,
      },
    });

    expect(screen.getByText("No trace events recorded.")).toBeInTheDocument();
  });

  it("renders handoff rows from summary.handoff normalization", () => {
    renderTraceSummarySection({
      summary: {
        data: {
          timeline: [],
          handoffRows: [
            {
              id: "handoff-from-agent",
              label: "From agent",
              value: "planner",
            },
            {
              id: "handoff-to-agent",
              label: "To agent",
              value: "reviewer",
              tone: "success",
            },
          ],
        },
        isLoading: false,
      },
    });

    expect(screen.getByText("From agent")).toBeInTheDocument();
    expect(screen.getByText("planner")).toBeInTheDocument();
    expect(screen.getByText("To agent")).toBeInTheDocument();
    expect(screen.getByText("reviewer")).toBeInTheDocument();
  });

  it("renders an empty handoff state when summary.handoff is missing instead of sample handoff rows", () => {
    renderTraceSummarySection({
      summary: {
        data: {
          timeline: [],
        },
        isLoading: false,
      },
    });

    expect(
      screen.getByText("No handoff data returned by trace summary endpoint."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Planner → retrieval")).not.toBeInTheDocument();
    expect(screen.queryByText("Handoff complete")).not.toBeInTheDocument();
  });

  it("renders retry groups and the empty retry state", () => {
    const { rerender } = renderTraceSummarySection({
      detail: {
        data: {
          rawEvents: [],
          retryGroups: [
            {
              id: "retry-group-api",
              label: "Tool call retry group",
              count: 3,
              reason: "HTTP 429 backoff",
            },
          ],
        },
        isLoading: false,
      },
    });

    expect(screen.getByText("Tool call retry group")).toBeInTheDocument();
    expect(screen.getByText("3")).toBeInTheDocument();
    expect(screen.getByText("HTTP 429 backoff")).toBeInTheDocument();

    rerender(
      <TraceSummarySection
        summarySection={{
          data: { timeline: [], handoffRows: [] },
          isLoading: false,
        }}
        detailSection={{
          data: { rawEvents: [], retryGroups: [] },
          isLoading: false,
        }}
        theme={workspaceDarkTheme}
      />,
    );

    expect(
      screen.getByText("No retry groups returned by trace endpoint."),
    ).toBeInTheDocument();
  });

  it("renders an empty retry state when retryGroups is missing instead of sample retry rows", () => {
    renderTraceSummarySection({
      detail: {
        data: {
          rawEvents: [],
        },
        isLoading: false,
      },
    });

    expect(
      screen.getByText("No retry groups returned by trace endpoint."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Tool call retry group")).not.toBeInTheDocument();
    expect(screen.queryByText("HTTP 429 backoff")).not.toBeInTheDocument();
  });

  it("renders loading, error/retry, empty, and local-shell states", async () => {
    const user = userEvent.setup();
    const retrySummary = jest.fn();
    const retryDetail = jest.fn();
    const { rerender } = renderTraceSummarySection({
      summary: { data: undefined, isLoading: true },
      detail: { data: undefined, isLoading: true },
    });

    expect(
      screen.getAllByTestId("trace-summary-loading").length,
    ).toBeGreaterThan(0);

    rerender(
      <TraceSummarySection
        summarySection={{
          data: { timeline: [], handoffRows: [] },
          isLoading: false,
          error: new Error("Summary endpoint failed"),
          onRetry: retrySummary,
        }}
        detailSection={{
          data: { rawEvents: [], retryGroups: [] },
          isLoading: false,
          error: new Error("Detail endpoint failed"),
          onRetry: retryDetail,
        }}
        theme={workspaceDarkTheme}
      />,
    );

    expect(screen.getByText("Summary endpoint failed")).toBeInTheDocument();
    expect(screen.getByText("Detail endpoint failed")).toBeInTheDocument();
    await user.click(
      within(
        screen.getByText("Trace summary endpoint").closest("article")!,
      ).getByRole("button", { name: "Retry" }),
    );
    await user.click(
      within(
        screen.getByText("Trace detail endpoint").closest("article")!,
      ).getByRole("button", { name: "Retry" }),
    );
    expect(retrySummary).toHaveBeenCalledTimes(1);
    expect(retryDetail).toHaveBeenCalledTimes(1);

    rerender(
      <TraceSummarySection
        summarySection={{
          data: { timeline: [], handoffRows: [] },
          isLoading: false,
        }}
        detailSection={{
          data: { rawEvents: [], retryGroups: [] },
          isLoading: false,
        }}
        theme={workspaceDarkTheme}
      />,
    );
    expect(screen.getByText("No trace events recorded.")).toBeInTheDocument();
    expect(
      screen.getByText("No handoff data returned by trace summary endpoint."),
    ).toBeInTheDocument();

    rerender(
      <RunInspectorPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="local-shell"
        sections={buildInspectorSections()}
        tabDots={{}}
        theme={workspaceDarkTheme}
        activeTab="trace"
        onTabChange={jest.fn()}
      />,
    );
    expect(
      screen.getByText("Run data will appear after first execution."),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("Trace · stage timeline"),
    ).not.toBeInTheDocument();
  });

  it("keeps Replay disabled with no mutation/no-op invocation", async () => {
    const user = userEvent.setup();
    const replayMutation = jest.fn();
    renderTraceSummarySection({
      summary: {
        data: { timeline: [], handoffRows: [], replayAvailable: false },
        isLoading: false,
      },
    });

    const replayButton = screen.getByRole("button", { name: /replay/i });
    expect(replayButton).toBeDisabled();
    expect(replayButton).toHaveAttribute("aria-disabled", "true");
    expect(replayButton).toHaveAttribute(
      "title",
      "The backend replay mutation contract is not finalized.",
    );
    await user.click(replayButton);
    expect(replayMutation).not.toHaveBeenCalled();
  });

  it("does not render old static TRACE_TIMELINE_ITEMS or TRACE_HANDOFF_ITEMS text", () => {
    renderTraceSummarySection({
      summary: {
        data: {
          timeline: TEST_TRACE_TIMELINE_ITEMS,
          handoffRows: TEST_TRACE_HANDOFF_ITEMS,
        },
        isLoading: false,
      },
    });

    expect(screen.getByText("API-only trace timeline")).toBeInTheDocument();
    expect(screen.getByText("API-only handoff")).toBeInTheDocument();
    expect(screen.queryByText("TRACE_TIMELINE_ITEMS")).not.toBeInTheDocument();
    expect(screen.queryByText("TRACE_HANDOFF_ITEMS")).not.toBeInTheDocument();
    expect(screen.queryByText("Planner → retrieval")).not.toBeInTheDocument();
    expect(screen.queryByText("Handoff complete")).not.toBeInTheDocument();
  });
});

describe("RunInspectorPanel states", () => {
  it("renders guardrails section loading, error, empty, and API data states", async () => {
    const user = userEvent.setup();
    const sections = buildInspectorSections();
    const onRetry = jest.fn();
    const { rerender } = render(
      <RunInspectorPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="persisted-run"
        sections={{
          ...sections,
          guardrails: { isLoading: true },
        }}
        tabDots={{}}
        theme={workspaceDarkTheme}
        activeTab="guardrails"
        onTabChange={jest.fn()}
      />,
    );

    expect(
      screen.getByTestId("guardrails-section-loading"),
    ).toBeInTheDocument();

    rerender(
      <RunInspectorPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="persisted-run"
        sections={{
          ...sections,
          guardrails: {
            isLoading: false,
            error: new Error("Guardrails query failed"),
            onRetry,
          },
        }}
        tabDots={{}}
        theme={workspaceDarkTheme}
        activeTab="guardrails"
        onTabChange={jest.fn()}
      />,
    );

    expect(screen.getByText("Guardrails query failed")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRetry).toHaveBeenCalledTimes(1);

    rerender(
      <RunInspectorPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="persisted-run"
        sections={{
          ...sections,
          guardrails: {
            isLoading: false,
            data: {
              summary: { passed: 4, total: 5, status: "warning" },
              checks: [],
              events: [],
            },
          },
        }}
        tabDots={{}}
        theme={workspaceDarkTheme}
        activeTab="guardrails"
        onTabChange={jest.fn()}
      />,
    );

    expect(
      screen.getByText("No guardrail checks or events yet"),
    ).toBeInTheDocument();

    rerender(
      <RunInspectorPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="persisted-run"
        sections={{
          ...sections,
          guardrails: {
            isLoading: false,
            data: {
              summary: { passed: 2, total: 3, status: "warning" },
              checks: [
                {
                  id: "api-check",
                  name: "API check",
                  status: "warning",
                  detail: "API detail",
                },
              ],
              events: [
                {
                  id: "api-event",
                  timestamp: "15:04:00",
                  checkId: "api-check",
                  status: "warning",
                  message: "API event only",
                },
              ],
            },
          },
        }}
        tabDots={{}}
        theme={workspaceDarkTheme}
        activeTab="guardrails"
        onTabChange={jest.fn()}
      />,
    );

    expect(screen.getByText("2/3")).toBeInTheDocument();
    expect(screen.getByText("API check")).toBeInTheDocument();
    expect(screen.getByText("API event only")).toBeInTheDocument();
    expect(screen.queryByText("dlp.scan output → ok")).not.toBeInTheDocument();
  });

  it("renders inspector loading, error, and empty section states", () => {
    const sections = buildInspectorSections();
    const onRetry = jest.fn();
    const { rerender } = render(
      <RunInspectorPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="persisted-run"
        sections={{
          ...sections,
          ops: { isLoading: true },
        }}
        tabDots={{}}
        theme={workspaceDarkTheme}
        activeTab="ops"
        onTabChange={jest.fn()}
      />,
    );

    expect(screen.getByTestId("inspector-section-loading")).toBeInTheDocument();

    rerender(
      <RunInspectorPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="persisted-run"
        sections={{
          ...sections,
          ops: {
            isLoading: false,
            error: new Error("Ops query failed"),
            onRetry,
          },
        }}
        tabDots={{}}
        theme={workspaceDarkTheme}
        activeTab="ops"
        onTabChange={jest.fn()}
      />,
    );

    expect(screen.getByText("Ops query failed")).toBeInTheDocument();

    rerender(
      <RunInspectorPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="persisted-run"
        sections={{
          ...sections,
          ops: { isLoading: false },
        }}
        tabDots={{}}
        theme={workspaceDarkTheme}
        activeTab="ops"
        onTabChange={jest.fn()}
      />,
    );

    expect(
      screen.getByText("No data is available for this inspector section yet."),
    ).toBeInTheDocument();
  });

  it("renders trace summary and detail endpoint states independently", async () => {
    const user = userEvent.setup();
    const retrySummary = jest.fn();
    const retryDetail = jest.fn();

    render(
      <RunInspectorPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="persisted-run"
        sections={{
          ...buildInspectorSections(),
          traceSummary: {
            data: undefined,
            isLoading: true,
            error: new Error("Summary query failed"),
            onRetry: retrySummary,
          },
          traceDetail: {
            data: {
              rawEvents: [
                {
                  id: "detail-event",
                  timestamp: "15:09:00",
                  laneId: "detail-lane",
                  level: "info",
                  message: "Detail endpoint event",
                },
              ],
              retryGroups: [
                {
                  id: "detail-retry",
                  label: "Detail retry group",
                  count: 2,
                },
              ],
            },
            isLoading: false,
            error: new Error("Detail query failed"),
            onRetry: retryDetail,
          },
        }}
        tabDots={{}}
        theme={workspaceDarkTheme}
        activeTab="trace"
        onTabChange={jest.fn()}
      />,
    );

    // Endpoint errors surface in both views; the raw cards are Technical-only.
    expect(screen.getByText("Summary query failed")).toBeInTheDocument();
    expect(screen.getByText("Detail query failed")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Technical" }));

    expect(screen.getByText("Detail retry group")).toBeInTheDocument();
    expect(
      screen.getAllByTestId("trace-summary-loading").length,
    ).toBeGreaterThan(0);

    await user.click(
      within(
        screen.getByText("Trace summary endpoint").closest("article")!,
      ).getByRole("button", { name: "Retry" }),
    );
    await user.click(
      within(
        screen.getByText("Trace detail endpoint").closest("article")!,
      ).getByRole("button", { name: "Retry" }),
    );

    expect(retrySummary).toHaveBeenCalledTimes(1);
    expect(retryDetail).toHaveBeenCalledTimes(1);
  });

  it("renders trace detail loading while summary data remains visible", async () => {
    const user = userEvent.setup();

    render(
      <RunInspectorPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="persisted-run"
        sections={{
          ...buildInspectorSections(),
          traceSummary: {
            data: {
              timeline: [
                {
                  id: "summary-timeline",
                  tone: "green",
                  time: "15:10:00",
                  title: "Summary timeline item",
                  detail: "Summary endpoint detail",
                },
              ],
              handoffRows: [
                {
                  id: "summary-handoff",
                  label: "Summary handoff",
                  value: "ok",
                },
              ],
            },
            isLoading: false,
          },
          traceDetail: {
            data: undefined,
            isLoading: true,
          },
        }}
        tabDots={{}}
        theme={workspaceDarkTheme}
        activeTab="trace"
        onTabChange={jest.fn()}
      />,
    );

    await user.click(screen.getByRole("button", { name: "Technical" }));

    expect(screen.getByText("Summary timeline item")).toBeInTheDocument();
    expect(screen.getByText("Summary handoff")).toBeInTheDocument();
    expect(
      screen.getAllByTestId("trace-summary-loading").length,
    ).toBeGreaterThan(0);
  });

  it("renders local-shell state before trace endpoint content", () => {
    render(
      <RunInspectorPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="local-shell"
        sections={{
          ...buildInspectorSections(),
          traceSummary: {
            data: {
              timeline: [
                {
                  id: "local-shell-trace",
                  tone: "green",
                  time: "15:11:00",
                  title: "Persisted trace item",
                  detail: "Should not render in local shell",
                },
              ],
              handoffRows: [],
            },
            isLoading: false,
          },
          traceDetail: {
            data: { rawEvents: [], retryGroups: [] },
            isLoading: false,
          },
        }}
        tabDots={{}}
        theme={workspaceDarkTheme}
        activeTab="trace"
        onTabChange={jest.fn()}
      />,
    );

    expect(
      screen.getByText("Run data will appear after first execution."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Persisted trace item")).not.toBeInTheDocument();
  });

  it("switches tabs and renders compact tool card", async () => {
    const user = userEvent.setup();
    const onTabChange = jest.fn();
    render(
      <RunInspectorPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="persisted-run"
        sections={buildInspectorSections()}
        tabDots={{}}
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

describe("Inspector accessibility", () => {
  const visibleTabs: WorkspaceTab[] = [
    "overview",
    "guardrails",
    "evidence",
    "trace",
    "memory",
    "ops",
  ];

  function expectExactlyOneSelectedTab(label: string) {
    const tabs = screen.getAllByRole("tab");
    const selectedTabs = tabs.filter(
      (tab) => tab.getAttribute("aria-selected") === "true",
    );

    expect(selectedTabs).toHaveLength(1);
    expect(selectedTabs[0]).toHaveAccessibleName(label);
  }

  it("exposes inspector tabs with selected state and an accessible landmark", async () => {
    const user = userEvent.setup();
    const onTabChange = jest.fn();

    render(
      <RunInspectorPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="persisted-run"
        sections={buildInspectorSections()}
        tabDots={{ guardrails: true }}
        theme={workspaceDarkTheme}
        activeTab="overview"
        onTabChange={onTabChange}
      />,
    );

    expect(screen.getByRole("tab", { name: "Overview" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(screen.getByRole("complementary")).toBeInTheDocument();
    expect(
      screen.getByRole("tablist", { name: "Run inspector tabs" }),
    ).toBeInTheDocument();
    const overviewPanel = screen.getByRole("tabpanel");
    expect(overviewPanel).toHaveAttribute(
      "aria-labelledby",
      "run-inspector-tab-overview",
    );
    expect(
      screen.getByTestId("inspector-tab-dot-guardrails"),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: "Trace" }));

    expect(onTabChange).toHaveBeenCalledWith("trace");
  });

  it("keeps exactly one InspectorTabs tab selected while clicking through every tab", async () => {
    const user = userEvent.setup();

    function InspectorTabsHarness() {
      const [activeTab, setActiveTab] = useState<WorkspaceTab>("overview");

      return (
        <InspectorTabs
          activeTab={activeTab}
          onTabChange={setActiveTab}
          theme={workspaceDarkTheme}
          tabDots={{}}
        />
      );
    }

    render(<InspectorTabsHarness />);

    for (const tab of visibleTabs) {
      const label = tab === "ops" ? "Ops" : tab[0].toUpperCase() + tab.slice(1);
      await user.click(screen.getByRole("tab", { name: label }));
      expectExactlyOneSelectedTab(label);
    }
  });

  it.each([
    ["overview", "Overview"],
    ["guardrails", "Guardrails"],
    ["evidence", "Evidence"],
    ["memory", "Memory"],
    ["ops", "Ops"],
  ] as const)(
    "makes %s section error retry actions reachable by role and name",
    (activeTab, title) => {
      const onRetry = jest.fn();
      const sections = buildInspectorSections();
      sections[activeTab] = {
        isLoading: false,
        error: new Error(`${title} failed`),
        onRetry,
      };

      render(
        <RunInspectorPanel
          run={TEST_AGENT_WORKSPACE_RUN}
          sessionState="persisted-run"
          sections={sections}
          tabDots={{}}
          theme={workspaceDarkTheme}
          activeTab={activeTab}
          onTabChange={jest.fn()}
        />,
      );

      const retryButton = screen.getByRole("button", { name: /retry/i });
      expect(retryButton).toBeEnabled();

      retryButton.click();
      expect(onRetry).toHaveBeenCalledTimes(1);
    },
  );

  it("makes trace endpoint error retry actions reachable by role and name", () => {
    const onRetrySummary = jest.fn();
    const onRetryDetail = jest.fn();
    const sections = buildInspectorSections();
    sections.traceSummary = {
      isLoading: false,
      error: new Error("Trace summary failed"),
      onRetry: onRetrySummary,
    };
    sections.traceDetail = {
      isLoading: false,
      error: new Error("Trace detail failed"),
      onRetry: onRetryDetail,
    };

    render(
      <RunInspectorPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="persisted-run"
        sections={sections}
        tabDots={{}}
        theme={workspaceDarkTheme}
        activeTab="trace"
        onTabChange={jest.fn()}
      />,
    );

    const retryButtons = screen.getAllByRole("button", { name: /retry/i });
    expect(retryButtons).toHaveLength(2);
    expect(retryButtons[0]).toBeEnabled();
    expect(retryButtons[1]).toBeEnabled();
  });

  it("keeps the Memory rollback action reachable by accessible name while disabling in-flight actions", () => {
    const sections = buildInspectorSections();
    // Keep the fixture contract explicit so this accessibility test fails clearly
    // if the normalized Memory section stops providing rollback rows.
    const memoryData = sections.memory.data;
    if (!memoryData) {
      throw new Error("Expected memory fixture data for accessibility test");
    }
    sections.memory = {
      ...sections.memory,
      data: {
        ...memoryData,
        items: memoryData.items.map((item, index) => ({
          ...item,
          canRollback: index === 0,
        })),
      },
    };

    render(
      <RunInspectorPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="persisted-run"
        sections={sections}
        tabDots={{}}
        theme={workspaceDarkTheme}
        activeTab="memory"
        onTabChange={jest.fn()}
        actions={{
          memory: {
            onRollback: jest.fn(),
            onExport: jest.fn(),
          },
        }}
        actionState={{
          memory: { isRollingBack: true, isExporting: true },
        }}
      />,
    );

    expect(
      screen.getByRole("button", { name: /rollback memory row/i }),
    ).toBeDisabled();
    // The export button is commented out in MemorySection for now; restore this
    // assertion alongside it.
  });

  it("keeps Trace Replay disabled with aria-disabled and prevents click handlers", async () => {
    const user = userEvent.setup();
    const onReplayButtonClick = jest.fn();

    render(
      <RunInspectorPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="persisted-run"
        sections={buildInspectorSections()}
        tabDots={{}}
        theme={workspaceDarkTheme}
        activeTab="trace"
        onTabChange={jest.fn()}
      />,
    );

    await user.click(screen.getByRole("button", { name: "Technical" }));

    const replayButton = screen.getByRole("button", { name: /replay/i });
    replayButton.addEventListener("click", onReplayButtonClick);
    expect(replayButton).toBeDisabled();
    expect(replayButton).toHaveAttribute("aria-disabled", "true");

    await user.click(replayButton);

    expect(onReplayButtonClick).not.toHaveBeenCalled();
  });

  it("preserves focus on a stable tab when rerendering into a loading state", () => {
    const sections = buildInspectorSections();
    const { rerender } = render(
      <RunInspectorPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="persisted-run"
        sections={sections}
        tabDots={{}}
        theme={workspaceDarkTheme}
        activeTab="overview"
        onTabChange={jest.fn()}
      />,
    );

    const overviewTab = screen.getByRole("tab", { name: "Overview" });
    overviewTab.focus();
    expect(overviewTab).toHaveFocus();

    rerender(
      <RunInspectorPanel
        run={TEST_AGENT_WORKSPACE_RUN}
        sessionState="persisted-run"
        sections={{
          ...sections,
          overview: { isLoading: true },
        }}
        tabDots={{}}
        theme={workspaceDarkTheme}
        activeTab="overview"
        onTabChange={jest.fn()}
      />,
    );

    expect(screen.getByTestId("inspector-section-loading")).toBeInTheDocument();
    expect(overviewTab).toHaveFocus();
  });
});
