import { render, screen } from "@testing-library/react";

import { MOCK_AGENT_WORKSPACE_RUN } from "../../__fixtures__/agentWorkspaceRunFixtures";
import { workspaceDarkTheme } from "../../theme";
import { MainOpsPanel } from "./MainOpsPanel";
import { MainTracePanel } from "./MainTracePanel";

describe("MainPanel empty states", () => {
  it("renders the Trace empty state when no trace data, events, metrics, or latency samples are available", () => {
    render(
      <MainTracePanel
        run={{
          ...MOCK_AGENT_WORKSPACE_RUN,
          metrics: undefined,
          trace: {
            activeTab: "timeline",
            tabs: [],
            axisLabels: [],
            lanes: [],
            segments: [],
          },
          traceEvents: [],
          latencySamples: [],
        }}
        theme={workspaceDarkTheme}
        data={{
          summaryTimeline: [],
          lanes: [],
          segments: [],
          traceEvents: [],
          rawEventCount: 0,
          retryGroups: [],
          latencySamples: [],
          metrics: undefined,
        }}
      />,
    );

    expect(screen.getByTestId("main-trace-panel-empty")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Trace summaries, timelines, lanes, segments, raw events, and retry groups will appear here when available.",
      ),
    ).toBeInTheDocument();
  });

  it("renders the Ops empty state when no metrics, evals, signals, latency, or regression data are available", () => {
    render(
      <MainOpsPanel
        run={{
          ...MOCK_AGENT_WORKSPACE_RUN,
          metrics: undefined,
          opsEvalMetrics: [],
          latencySamples: [],
        }}
        theme={workspaceDarkTheme}
        data={{
          metrics: undefined,
          evalMetrics: [],
          opsEvalMetrics: [],
          signals: [],
          opsSignals: [],
          latencySamples: [],
          regressionWatch: [],
        }}
      />,
    );

    expect(screen.getByTestId("main-ops-panel-empty")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Metrics, eval metrics, signals, latency samples, and regression watch data will appear here when available.",
      ),
    ).toBeInTheDocument();
  });
});
