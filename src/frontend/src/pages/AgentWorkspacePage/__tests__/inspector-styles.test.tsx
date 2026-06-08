import { render, screen } from "@testing-library/react";
import { MOCK_AGENT_WORKSPACE_RUN } from "../__fixtures__/agentWorkspaceRunFixtures";
import { RunInspectorPanel } from "../components/RunInspectorPanel";
import { workspaceLightTheme } from "../theme";
import type { InspectorSectionMap } from "../types";

function buildInspectorSections(): InspectorSectionMap {
  return {
    guardrails: {
      data: {
        guardrails: MOCK_AGENT_WORKSPACE_RUN.guardrails,
        guardrailChecks: MOCK_AGENT_WORKSPACE_RUN.guardrailChecks,
        guardrailEvents: MOCK_AGENT_WORKSPACE_RUN.guardrailEvents,
      },
      isLoading: false,
    },
    evidence: {
      data: {
        evidence: MOCK_AGENT_WORKSPACE_RUN.evidence,
        evidenceSources: MOCK_AGENT_WORKSPACE_RUN.evidenceSources,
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
      data: { memoryLedger: MOCK_AGENT_WORKSPACE_RUN.memoryLedger },
      isLoading: false,
    },
    ops: {
      data: {
        opsEvalMetrics: MOCK_AGENT_WORKSPACE_RUN.opsEvalMetrics,
        latencySamples: MOCK_AGENT_WORKSPACE_RUN.latencySamples,
        metrics: MOCK_AGENT_WORKSPACE_RUN.metrics,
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
