import { fireEvent, render, screen, within } from "@testing-library/react";
import type { WorkspaceRunEvidenceResponse } from "@/controllers/API/queries/workspace";
import { TEST_AGENT_WORKSPACE_RUN } from "../__fixtures__/agentWorkspaceRunFixtures";
import { normalizeEvidenceSection } from "../normalizeEvidenceSection";
import { workspaceDarkTheme } from "../theme";
import type { InspectorSectionMap } from "../types";
import { EvidenceSection } from "./EvidenceSection";
import { RunInspectorPanel } from "./RunInspectorPanel";

const buildEvidenceResponse = (
  overrides: Partial<WorkspaceRunEvidenceResponse> = {},
): WorkspaceRunEvidenceResponse => ({
  summary: {},
  sources: [],
  evidenceSources: [],
  confidence: null,
  freshness: null,
  ...overrides,
});

const renderEvidenceResponse = (response: WorkspaceRunEvidenceResponse) => {
  const data = normalizeEvidenceSection(response);
  if (!data) {
    throw new Error("Evidence response did not normalize");
  }

  return render(
    <EvidenceSection
      section={{ data, isLoading: false }}
      theme={workspaceDarkTheme}
    />,
  );
};

const buildInspectorSections = (): InspectorSectionMap => ({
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
    data: normalizeEvidenceSection(
      buildEvidenceResponse({
        evidenceSources: [
          {
            id: "local-shell-source",
            name: "Local shell source should stay hidden",
            nameRedacted: false,
            sourceType: "document",
            confidence: 0.8,
            freshness: "5m",
            metadata: {},
            createdAt: "2026-06-08T12:00:00Z",
          },
        ],
        confidence: 0.8,
        freshness: "5m",
      }),
    ),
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
});

describe("EvidenceSection", () => {
  it("renders summary cards and sources from normalized API data without static fallback metrics", () => {
    renderEvidenceResponse(
      buildEvidenceResponse({
        evidenceSources: [
          {
            id: "warehouse-source",
            name: "Revenue warehouse",
            nameRedacted: false,
            sourceType: "table",
            confidence: 0.92,
            freshness: "3m",
            metadata: {
              freshnessScore: 96,
              warehouse: "analytics",
              queryHash: "hash-123",
            },
            createdAt: "2026-06-08T12:00:00Z",
          },
        ],
        confidence: 0.92,
        freshness: "3m",
      }),
    );

    const section = screen.getByTestId("evidence-section");
    expect(within(section).getByText("Where this answer came from")).toBeInTheDocument();
    expect(within(section).getByText("Sources")).toBeInTheDocument();
    expect(within(section).getAllByText("Confidence")).toHaveLength(1);
    expect(within(section).getAllByText("92%")).toHaveLength(1);
    expect(within(section).getAllByText("Freshness").length).toBeGreaterThan(0);
    expect(within(section).getAllByText("3m")).toHaveLength(2);
    expect(within(section).getByText("Details")).toBeInTheDocument();
    // Sources and Details both read "1" here: one source, and it carries supporting detail.
    expect(within(section).getAllByText("1")).toHaveLength(2);
    expect(within(section).getAllByText("Revenue warehouse")).toHaveLength(2);
    expect(
      within(section).getByText(
        "table · fresh 3m · conf 92% · ref hash-123",
      ),
    ).toBeInTheDocument();

    expect(screen.queryByText("Warehouse")).not.toBeInTheDocument();
    expect(screen.queryByText("Rows scanned")).not.toBeInTheDocument();
    expect(screen.queryByText("Query hash")).not.toBeInTheDocument();
    expect(screen.queryByText("Policy corpus")).not.toBeInTheDocument();
    expect(screen.queryByText("Source ledger")).not.toBeInTheDocument();
    expect(section).not.toHaveTextContent("SELECT");
    expect(
      screen.queryByText("Conversation transcript"),
    ).not.toBeInTheDocument();
  });

  it("prefers evidenceSources over sources and redacts original names", () => {
    renderEvidenceResponse(
      buildEvidenceResponse({
        sources: [
          {
            id: "legacy-source",
            name: "Legacy source should not render",
            nameRedacted: false,
            sourceType: "document",
            confidence: 0.4,
            freshness: "old",
            metadata: {},
            createdAt: "2026-06-08T12:00:00Z",
          },
        ],
        evidenceSources: [
          {
            id: "redacted-source",
            name: "Sensitive customer ledger",
            nameRedacted: true,
            sourceType: "query",
            confidence: null,
            freshness: null,
            metadata: {},
            createdAt: "2026-06-08T12:00:00Z",
          },
        ],
        confidence: null,
        freshness: null,
      }),
    );

    expect(screen.getAllByText("Redacted source")).toHaveLength(2);
    expect(
      screen.queryByText("Sensitive customer ledger"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText("Legacy source should not render"),
    ).not.toBeInTheDocument();
    expect(screen.getByText("query")).toBeInTheDocument();
    expect(screen.getByText("Confidence —")).toBeInTheDocument();
    expect(screen.getByText("Freshness —")).toBeInTheDocument();
  });

  it("renders normalized fractional freshness scores as 0-100 bar widths", () => {
    renderEvidenceResponse(
      buildEvidenceResponse({
        evidenceSources: [
          {
            id: "fresh-source",
            name: "Fresh source",
            nameRedacted: false,
            sourceType: "document",
            confidence: 0.92,
            freshness: "3m",
            metadata: { freshnessScore: 0.95 },
            createdAt: "2026-06-08T12:00:00Z",
          },
        ],
        confidence: 0.92,
        freshness: "3m",
      }),
    );

    const section = screen.getByTestId("evidence-section");
    expect(section.querySelector('div[style*="width: 95%"]')).toBeTruthy();
  });

  it("renders loading, retryable error, and empty states", () => {
    const onRetry = jest.fn();
    const { rerender } = render(
      <EvidenceSection
        section={{ isLoading: true }}
        theme={workspaceDarkTheme}
      />,
    );

    expect(screen.getByTestId("evidence-section-loading")).toBeInTheDocument();
    expect(screen.getByLabelText("Loading evidence")).toBeInTheDocument();

    rerender(
      <EvidenceSection
        section={{
          isLoading: false,
          error: new Error("Evidence failed"),
          onRetry,
        }}
        theme={workspaceDarkTheme}
      />,
    );

    expect(screen.getByTestId("evidence-section-error")).toBeInTheDocument();
    expect(screen.getByText("Evidence failed")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRetry).toHaveBeenCalledTimes(1);

    rerender(
      <EvidenceSection
        section={{
          isLoading: false,
          data: {
            summaryCards: [],
            sourceRows: [],
            confidenceLabel: "—",
            freshnessLabel: "—",
            freshnessItems: [],
          },
        }}
        theme={workspaceDarkTheme}
      />,
    );

    expect(screen.getByTestId("evidence-section-empty")).toBeInTheDocument();
    expect(
      screen.getByText("No company data was referenced for this answer."),
    ).toBeInTheDocument();
  });

  it("renders the empty company data state when normalized sources are empty", () => {
    renderEvidenceResponse(
      buildEvidenceResponse({
        summary: { available: true },
        confidence: 0.88,
        freshness: "fresh",
      }),
    );

    expect(screen.getByTestId("evidence-section-empty")).toBeInTheDocument();
    expect(
      screen.getByText("No company data was referenced for this answer."),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("Sources used for this answer"),
    ).not.toBeInTheDocument();
  });

  it("renders failed no-answer empty state instead of no company data copy", () => {
    render(
      <EvidenceSection
        section={{
          isLoading: false,
          data: {
            summaryCards: [],
            sourceRows: [],
            confidenceLabel: "—",
            freshnessLabel: "—",
            freshnessItems: [],
          },
        }}
        theme={workspaceDarkTheme}
        fallbackRun={{ ...TEST_AGENT_WORKSPACE_RUN, status: "FAILED" }}
      />,
    );

    expect(screen.getByTestId("evidence-section-failed-empty")).toHaveTextContent(
      "Evidence is unavailable because the run failed before producing an answer.",
    );
    expect(
      screen.queryByText("No company data was referenced for this answer."),
    ).not.toBeInTheDocument();
  });

  it("renders one table source name in Sources used", () => {
    renderEvidenceResponse(
      buildEvidenceResponse({
        evidenceSources: [
          {
            id: "table-source",
            name: "Revenue warehouse",
            nameRedacted: false,
            sourceType: "table",
            confidence: 0.92,
            freshness: "3m",
            metadata: {},
            createdAt: "2026-06-08T12:00:00Z",
          },
        ],
      }),
    );

    expect(screen.getByTestId("evidence-section")).toBeInTheDocument();
    expect(screen.getByText("Sources used for this answer")).toBeInTheDocument();
    expect(screen.getAllByText("Revenue warehouse").length).toBeGreaterThan(0);
  });

  it("renders redacted sources without the original source name", () => {
    renderEvidenceResponse(
      buildEvidenceResponse({
        evidenceSources: [
          {
            id: "redacted-table-source",
            name: "Sensitive payroll table",
            nameRedacted: true,
            sourceType: "table",
            confidence: 0.92,
            freshness: "3m",
            metadata: {},
            createdAt: "2026-06-08T12:00:00Z",
          },
        ],
      }),
    );

    expect(screen.getAllByText("Redacted source").length).toBeGreaterThan(0);
    expect(
      screen.queryByText("Sensitive payroll table"),
    ).not.toBeInTheDocument();
  });

  it("uses the local-shell inspector state instead of rendering evidence data", () => {
    render(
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
    expect(screen.queryByTestId("evidence-section")).not.toBeInTheDocument();
    expect(
      screen.queryByText("Local shell source should stay hidden"),
    ).not.toBeInTheDocument();
  });

  it("keeps both lists short enough to sit on screen together", () => {
    const evidenceSources = Array.from({ length: 15 }, (_unused, index) => ({
      id: `source-${index}`,
      runId: "run-1",
      name: `amazon_inventory_planning_analytics.load_amazon_vat_transactions_m${index}_2025`,
      nameRedacted: false,
      sourceType: "table",
      confidence: null,
      freshness: "1m",
      metadata: {},
      createdAt: "2026-08-05T07:00:00Z",
    }));

    renderEvidenceResponse(buildEvidenceResponse({ evidenceSources } as never));

    // Above five rows both cards become bounded scroll areas, so neither pushes the other off the
    // panel. Every row still renders -- nothing is hidden from the DOM or from assistive tech.
    expect(screen.getByTestId("evidence-sources-scroll")).toBeInTheDocument();
    expect(screen.getByTestId("evidence-freshness-scroll")).toBeInTheDocument();
    expect(screen.getAllByText("Amazon vat transactions m0 2025")).toHaveLength(2);
    expect(screen.getAllByText("Amazon vat transactions m14 2025")).toHaveLength(2);
  });

  it("leaves short lists unbounded so a single source needs no scrolling", () => {
    renderEvidenceResponse(
      buildEvidenceResponse({
        evidenceSources: [
          {
            id: "only-source",
            runId: "run-1",
            name: "amazon_inventory_planning_analytics.vw_reorder_candidates",
            nameRedacted: false,
            sourceType: "table",
            confidence: null,
            freshness: "1m",
            metadata: {},
            createdAt: "2026-08-05T07:00:00Z",
          },
        ],
      } as never),
    );

    expect(
      screen.queryByTestId("evidence-sources-scroll"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByTestId("evidence-freshness-scroll"),
    ).not.toBeInTheDocument();
  });
});
