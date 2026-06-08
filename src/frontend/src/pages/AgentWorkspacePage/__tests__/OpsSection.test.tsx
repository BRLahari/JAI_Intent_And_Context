import { fireEvent, render, screen, within } from "@testing-library/react";

import { OpsSection } from "../components/OpsSection";
import { workspaceLightTheme } from "../theme";
import type { InspectorQuerySection, NormalizedOps } from "../types";

const STATIC_OPS_SIGNAL_LABELS = [
  "Tool retries",
  "Loop detector",
  "Cost trajectory",
  "Latency spike (5m)",
];

const buildOpsData = (
  overrides: Partial<NormalizedOps> = {},
): NormalizedOps => ({
  evalMetrics: [
    {
      id: "metric-pass",
      name: "Grounding quality",
      score: 0.96,
      threshold: 0.8,
      status: "pass",
    },
    {
      id: "metric-warning",
      name: "Budget guard",
      score: 0.72,
      threshold: 0.75,
      status: "warning",
    },
    {
      id: "metric-failed",
      name: "Policy score",
      score: 0.41,
      threshold: 0.7,
      status: "failed",
    },
  ],
  signals: [
    {
      id: "signal-default",
      label: "Planner retries from API",
      value: "1 retry",
      tone: "default",
    },
    {
      id: "signal-warning",
      label: "Loop detector from API",
      value: "watching",
      tone: "warning",
    },
    {
      id: "signal-success",
      label: "Cost trajectory from API",
      value: "stable",
      tone: "success",
    },
  ],
  latencySamples: [
    { timestamp: "12:00", p50Ms: 80, p95Ms: 100 },
    { timestamp: "12:05", p50Ms: 90, p95Ms: 120 },
    { timestamp: "12:10", p50Ms: 140, p95Ms: 180 },
  ],
  regressionWatch: {
    openCount: 5,
    label: "open regressions from API",
    trendPoints: [0, 2, 5],
  },
  summary: {
    retryCount: 1,
    spikeCount: 1,
    eventCount: 11,
    budgetUsedLabel: "42%",
  },
  computedAt: "2026-06-08T12:10:00Z",
  ...overrides,
});

const renderOpsSection = (
  section: Partial<InspectorQuerySection<NormalizedOps>> = {},
  sessionState?: "none" | "local-shell" | "persisted-run",
) =>
  render(
    <OpsSection
      section={{
        data: buildOpsData(),
        isLoading: false,
        error: null,
        ...section,
      }}
      theme={workspaceLightTheme}
      sessionState={sessionState}
    />,
  );

describe("OpsSection", () => {
  it("renders ops summary and computed freshness from normalized API data", () => {
    renderOpsSection();

    expect(screen.getByText("Ops summary")).toBeInTheDocument();
    expect(
      screen.getByText("Computed 2026-06-08T12:10:00Z"),
    ).toBeInTheDocument();

    const summaryMetrics = screen.getByLabelText("Ops summary metrics");
    expect(within(summaryMetrics).getByText("Retries")).toBeInTheDocument();
    expect(
      within(summaryMetrics).getByText("Latency spikes"),
    ).toBeInTheDocument();
    expect(within(summaryMetrics).getByText("Events")).toBeInTheDocument();
    expect(within(summaryMetrics).getByText("Budget used")).toBeInTheDocument();
    expect(within(summaryMetrics).getByText("11")).toBeInTheDocument();
    expect(within(summaryMetrics).getByText("42%")).toBeInTheDocument();
    expect(screen.getByText("Latency watch")).toBeInTheDocument();
  });
  it("renders eval metrics from normalized API data", () => {
    renderOpsSection();

    expect(screen.getByText("Eval health")).toBeInTheDocument();
    expect(screen.getByText("Grounding quality")).toBeInTheDocument();
    expect(screen.getByText("Budget guard")).toBeInTheDocument();
    expect(screen.getByText("Policy score")).toBeInTheDocument();
    expect(screen.getByText("0.96")).toBeInTheDocument();
    expect(screen.getByText("0.72")).toBeInTheDocument();
    expect(screen.getByText("0.41")).toBeInTheDocument();
    expect(screen.getByText("/ 0.80")).toBeInTheDocument();
    expect(screen.getByText("/ 0.75")).toBeInTheDocument();
    expect(screen.getByText("/ 0.70")).toBeInTheDocument();
  });

  it("uses metric.status for pass, warning, and failed visual state", () => {
    renderOpsSection();

    expect(screen.getByText("0.96")).toHaveStyle({
      color: workspaceLightTheme.success,
    });
    expect(screen.getByText("0.72")).toHaveStyle({
      color: workspaceLightTheme.warning,
    });
    expect(screen.getByText("0.41")).toHaveStyle({
      color: workspaceLightTheme.error,
    });
  });

  it("renders ops signals from normalized API data and not former static labels", () => {
    renderOpsSection();

    expect(screen.getByText("Anomaly / loop signals")).toBeInTheDocument();
    expect(screen.getByText("Planner retries from API")).toBeInTheDocument();
    expect(screen.getByText("1 retry")).toBeInTheDocument();
    expect(screen.getByText("Loop detector from API")).toBeInTheDocument();
    expect(screen.getByText("watching")).toHaveStyle({
      color: workspaceLightTheme.warning,
    });
    expect(screen.getByText("Cost trajectory from API")).toBeInTheDocument();
    expect(screen.getByText("stable")).toHaveStyle({
      color: workspaceLightTheme.success,
    });

    for (const label of STATIC_OPS_SIGNAL_LABELS) {
      expect(screen.queryByText(label)).not.toBeInTheDocument();
    }
  });

  it("renders latency samples with the latest p95 and spike indicator", () => {
    renderOpsSection();

    expect(screen.getByText("Latency samples")).toBeInTheDocument();
    expect(screen.getByText("180ms")).toBeInTheDocument();
    expect(screen.getByText("Spike detected")).toHaveStyle({
      color: workspaceLightTheme.warning,
    });
    expect(screen.getByText("Baseline p95 110ms")).toBeInTheDocument();
    expect(screen.getByText("12:10")).toBeInTheDocument();
    expect(screen.getByText("p50 140ms")).toBeInTheDocument();
    expect(screen.getByText("p95 180ms")).toBeInTheDocument();
  });

  it("renders regression watch openCount, label, and trendPoints from API data", () => {
    const { container } = renderOpsSection();

    expect(screen.getByText("Regression watch")).toBeInTheDocument();
    expect(screen.getByText("5")).toHaveStyle({
      color: workspaceLightTheme.warning,
    });
    expect(screen.getByText("open regressions from API")).toBeInTheDocument();
    expect(container.querySelector("polyline")).toHaveAttribute(
      "points",
      "4.0,36.0 60.0,24.8 116.0,8.0",
    );
    expect(screen.queryByText("3")).not.toBeInTheDocument();
  });

  it("renders the loading state", () => {
    renderOpsSection({ data: undefined, isLoading: true });

    expect(screen.getByTestId("inspector-section-loading")).toHaveTextContent(
      "Ops",
    );
  });

  it("renders the error and retry state", () => {
    const onRetry = jest.fn();
    renderOpsSection({ data: undefined, error: "Ops unavailable", onRetry });

    expect(screen.getByTestId("inspector-section-error")).toHaveTextContent(
      "Ops unavailable",
    );
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("renders the empty state", () => {
    renderOpsSection({ data: undefined });

    expect(screen.getByTestId("inspector-section-empty")).toHaveTextContent(
      "No data is available for this inspector section yet.",
    );
  });

  it("renders the local-shell state", () => {
    renderOpsSection({ data: undefined }, "local-shell");

    expect(screen.getByTestId("inspector-section-empty")).toHaveTextContent(
      "Local shell ops",
    );
    expect(screen.getByTestId("inspector-section-empty")).toHaveTextContent(
      "Ops telemetry is unavailable in a local shell.",
    );
  });
});
