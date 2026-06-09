import { render, screen } from "@testing-library/react";
import { MOCK_AGENT_WORKSPACE_RUN } from "../__fixtures__/agentWorkspaceRunFixtures";
import { RunInspectorPanel } from "../components/RunInspectorPanel";
import { workspaceLightTheme } from "../theme";
import type { InspectorSectionMap } from "../types";

function buildInspectorSections(): InspectorSectionMap {
  return {
    overview: {
      data: MOCK_AGENT_WORKSPACE_RUN,
      isLoading: false,
    },
    guardrails: {
      data: {
        summary: MOCK_AGENT_WORKSPACE_RUN.guardrails,
        checks: MOCK_AGENT_WORKSPACE_RUN.guardrailChecks,
        events: MOCK_AGENT_WORKSPACE_RUN.guardrailEvents,
      },
      isLoading: false,
    },
    evidence: {
      data: {
        summaryCards: [
          {
            id: "sources",
            label: "Sources",
            value: String(MOCK_AGENT_WORKSPACE_RUN.evidenceSources.length),
          },
        ],
        sourceRows: MOCK_AGENT_WORKSPACE_RUN.evidenceSources.map((source) => ({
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
        freshnessLabel: MOCK_AGENT_WORKSPACE_RUN.evidence.freshness,
        freshnessItems: MOCK_AGENT_WORKSPACE_RUN.evidenceSources.map(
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
        trace: MOCK_AGENT_WORKSPACE_RUN.trace,
        traceEvents: MOCK_AGENT_WORKSPACE_RUN.traceEvents,
        retryGroups: MOCK_AGENT_WORKSPACE_RUN.trace.retryGroups,
        latencySamples: MOCK_AGENT_WORKSPACE_RUN.latencySamples,
        metrics: MOCK_AGENT_WORKSPACE_RUN.metrics,
      },
      isLoading: false,
    },
    memory: {
      data: {
        items: MOCK_AGENT_WORKSPACE_RUN.memoryLedger.map((row) => ({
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
        evalMetrics: MOCK_AGENT_WORKSPACE_RUN.opsEvalMetrics,
        latencySamples: MOCK_AGENT_WORKSPACE_RUN.latencySamples,
        signals: [],
        regressionWatch: {
          openCount: 0,
          label: "open regressions",
          trendPoints: [],
        },
        summary: {
          retryCount: MOCK_AGENT_WORKSPACE_RUN.metrics.retryCount,
          spikeCount: MOCK_AGENT_WORKSPACE_RUN.metrics.spikeCount,
          eventCount: MOCK_AGENT_WORKSPACE_RUN.metrics.eventCount,
          budgetUsedLabel: MOCK_AGENT_WORKSPACE_RUN.metrics.budgetUsedLabel,
        },
        computedAt: null,
      },
      isLoading: false,
    },
  };
}

describe("Inspector card elevation", () => {
  it("applies shadowSoft to overview cards", () => {
    render(
      <RunInspectorPanel
        run={MOCK_AGENT_WORKSPACE_RUN}
        sessionState="persisted-run"
        sections={buildInspectorSections()}
        tabDots={{}}
        theme={workspaceLightTheme}
        activeTab="overview"
        onTabChange={jest.fn()}
      />,
    );
    expect(screen.getByText("Current run").closest("section")).toHaveStyle({
      boxShadow: workspaceLightTheme.shadowSoft,
    });
    expect(
      screen.getByText("Blocked / unresolved").closest("section"),
    ).toHaveStyle({ boxShadow: workspaceLightTheme.shadowSoft });
    expect(screen.getByText("Uncertainty").closest("section")).toHaveStyle({
      boxShadow: workspaceLightTheme.shadowSoft,
    });
    expect(
      screen.getByText("Tool choice — why Snowflake SQL").closest("section"),
    ).toHaveStyle({ boxShadow: workspaceLightTheme.shadowSoft });
  });
});
