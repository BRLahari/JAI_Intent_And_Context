import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactElement } from "react";

import {
  MainEvidencePanel,
  MainGuardrailsPanel,
  MainMemoryPanel,
  MainOpsPanel,
  MainTracePanel,
} from "../components/main-panels";
import { workspaceDarkTheme } from "../theme";

type PanelCase = {
  name: string;
  testId: string;
  loadingText: RegExp;
  emptyText: RegExp;
  dataText: RegExp;
  render: (props?: Record<string, unknown>) => ReactElement;
};

const retryError = new Error("Panel request failed");

const panelCases: PanelCase[] = [
  {
    name: "MainGuardrailsPanel",
    testId: "main-guardrails-panel",
    loadingText: /loading guardrail checks/i,
    emptyText: /guardrail summaries, checks, and events will appear here/i,
    dataText: /prompt injection check/i,
    render: (props = {}) => (
      <MainGuardrailsPanel
        theme={workspaceDarkTheme}
        data={{
          summary: "Guardrail summary returned by API",
          checks: [
            {
              id: "guard-check-1",
              name: "Prompt injection check",
              status: "pass",
              detail: "No injection detected",
            },
          ],
          events: [
            {
              id: "guard-event-1",
              status: "pass",
              message: "Guardrail event rendered",
              createdAt: "12:04",
            },
          ],
        }}
        {...props}
      />
    ),
  },
  {
    name: "MainEvidencePanel",
    testId: "main-evidence-panel",
    loadingText: /loading evidence sources/i,
    emptyText:
      /evidence summaries, sources, confidence, and freshness will appear here/i,
    dataText: /warehouse revenue table/i,
    render: (props = {}) => (
      <MainEvidencePanel
        theme={workspaceDarkTheme}
        data={{
          summary: "Evidence summary returned by API",
          confidence: 0.87,
          freshness: "fresh 3m",
          sources: [
            {
              id: "evidence-source-1",
              name: "Warehouse revenue table",
              nameRedacted: false,
              sourceType: "warehouse",
              confidence: 0.87,
              freshness: "3m",
              metadata: {},
              createdAt: "2026-01-03T12:04:00Z",
            },
          ],
        }}
        {...props}
      />
    ),
  },
  {
    name: "MainTracePanel",
    testId: "main-trace-panel",
    loadingText: /loading run trace/i,
    emptyText:
      /trace summaries, timelines, lanes, segments, raw events, and retry groups will appear here/i,
    dataText: /planner lane/i,
    render: (props = {}) => (
      <MainTracePanel
        theme={workspaceDarkTheme}
        data={{
          summary: "Trace summary returned by API",
          summaryTimeline: [
            {
              id: "trace-summary-1",
              time: "12:04",
              title: "Planning completed",
              detail: "Trace summary detail",
              tone: "green",
            },
          ],
          lanes: [{ id: "planner", label: "Planner lane" }],
          segments: [
            {
              id: "segment-1",
              left: 4,
              top: 8,
              width: 24,
              height: 12,
              tone: "blue",
            },
          ],
          rawEventCount: 3,
          retryGroups: [
            {
              id: "retry-group-1",
              label: "Tool retry group",
              count: 1,
              reason: "rate limit",
            },
          ],
        }}
        {...props}
      />
    ),
  },
  {
    name: "MainMemoryPanel",
    testId: "main-memory-panel",
    loadingText: /loading memory ledger/i,
    emptyText: /memory ledger rows will appear here/i,
    dataText: /customer_risk_profile/i,
    render: (props = {}) => (
      <MainMemoryPanel
        theme={workspaceDarkTheme}
        data={{
          ledgerRows: [
            {
              id: "memory-row-1",
              scope: "session",
              key: "customer_risk_profile",
              value: "low churn risk",
              reason: "stored from run",
              expiry: "2026-02-01",
              rollbackAllowed: true,
            },
          ],
        }}
        {...props}
      />
    ),
  },
  {
    name: "MainOpsPanel",
    testId: "main-ops-panel",
    loadingText: /loading operational signals/i,
    emptyText:
      /metrics, eval metrics, signals, latency samples, and regression watch data will appear here/i,
    dataText: /faithfulness score/i,
    render: (props = {}) => (
      <MainOpsPanel
        theme={workspaceDarkTheme}
        data={{
          metrics: {
            p50Ms: 210,
            p95Ms: 420,
            tokenCount: 1240,
            costUsd: 1.84,
            eventCount: 7,
            retryCount: 1,
            spikeCount: 0,
            budgetUsedLabel: "18%",
          },
          opsEvalMetrics: [
            {
              id: "ops-eval-1",
              name: "Faithfulness score",
              score: 0.96,
              threshold: 0.9,
              status: "pass",
            },
          ],
          opsSignals: [
            { id: "ops-signal-1", label: "Queue depth", value: "normal" },
          ],
          latencySamples: [{ timestamp: "12:04", p50Ms: 210, p95Ms: 420 }],
          regressionWatch: {
            openCount: 0,
            label: "Regression watch",
            trendPoints: [],
          },
        }}
        {...props}
      />
    ),
  },
];

describe("Agent workspace main panels", () => {
  it.each(panelCases)(
    "$name renders loading state",
    ({ render: renderPanel, testId, loadingText }) => {
      render(renderPanel({ data: undefined, isLoading: true }));

      expect(screen.getByTestId(`${testId}-loading`)).toBeInTheDocument();
      expect(screen.getByText(loadingText)).toBeInTheDocument();
    },
  );

  it.each(panelCases)(
    "$name renders error state and retry action",
    async ({ render: renderPanel, testId }) => {
      const user = userEvent.setup();
      const onRetry = jest.fn();

      render(renderPanel({ data: undefined, error: retryError, onRetry }));

      expect(screen.getByTestId(`${testId}-error`)).toBeInTheDocument();
      expect(screen.getByText("Panel request failed")).toBeInTheDocument();

      await user.click(screen.getByTestId(`${testId}-retry`));
      expect(onRetry).toHaveBeenCalledTimes(1);
    },
  );

  it.each(panelCases)(
    "$name renders empty state",
    ({ render: renderPanel, testId, emptyText }) => {
      render(renderPanel({ data: undefined }));

      expect(screen.getByTestId(`${testId}-empty`)).toBeInTheDocument();
      expect(screen.getByText(emptyText)).toBeInTheDocument();
    },
  );

  it.each(panelCases)(
    "$name renders data state",
    ({ render: renderPanel, testId, dataText }) => {
      render(renderPanel());

      expect(screen.getByTestId(`${testId}-data`)).toBeInTheDocument();
      expect(screen.getByText(dataText)).toBeInTheDocument();
    },
  );
});
