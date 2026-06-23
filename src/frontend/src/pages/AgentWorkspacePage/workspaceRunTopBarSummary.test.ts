import type { WorkspaceRunTopBarResponse } from "@/controllers/API/queries/workspace";
import { TEST_AGENT_WORKSPACE_RUN } from "./__fixtures__/agentWorkspaceRunFixtures";
import { mergeWorkspaceRunTopBarSummary } from "./workspaceRunTopBarSummary";

const buildTopBarSummary = (
  overrides: Partial<WorkspaceRunTopBarResponse> = {},
): WorkspaceRunTopBarResponse => ({
  id: "A-2026-0526",
  title: "Summary title from TopBar",
  status: "BLOCKED",
  environment: "PROD · eu-central-1",
  scope: "finance_write",
  tenant: "tenant: summary",
  display: {
    environmentChipText: "PROD · eu-central-1",
    scopeChipText: "finance_write",
    scopeLocked: false,
    tenantChipText: "tenant: summary",
    topBarTitle: "Summary TopBar title",
    statusText: "BLOCKED",
    progressLetters: ["p", "r", "v"],
    approvalsText: "2 approvals pending",
    runHeaderChipValues: {
      runId: "run · summary",
      path: "summary_agent → reviewer",
    },
  },
  stages: [
    { id: "stage-plan-summary", label: "Plan", status: "DONE", position: 1 },
    {
      id: "stage-validate-summary",
      label: "Validate",
      status: "ACTIVE",
      position: 2,
    },
    {
      id: "stage-respond-summary",
      label: "Respond",
      status: "PENDING",
      position: 3,
    },
  ],
  metricsText: {
    step: "step 6/9",
    elapsed: "00:01:42",
    events: "∞ 1,024",
    p95: "p95 815ms",
    tokens: "token 9,876",
    cost: "$ 12.34",
  },
  approvalSummary: { pendingCount: 2 },
  notificationSummary: {
    warningCount: 3,
    errorCount: 4,
    attentionCount: 7,
  },
  ...overrides,
});

describe("mergeWorkspaceRunTopBarSummary", () => {
  it("updates only TopBar-safe summary fields and keeps full detail references", () => {
    const existingRun = {
      ...TEST_AGENT_WORKSPACE_RUN,
      trace: { ...TEST_AGENT_WORKSPACE_RUN.trace },
      evidence: { ...TEST_AGENT_WORKSPACE_RUN.evidence },
      memoryLedger: [...TEST_AGENT_WORKSPACE_RUN.memoryLedger],
      events: [...TEST_AGENT_WORKSPACE_RUN.events],
      traceEvents: [...TEST_AGENT_WORKSPACE_RUN.traceEvents],
      evidenceSources: [...TEST_AGENT_WORKSPACE_RUN.evidenceSources],
      guardrailChecks: [...TEST_AGENT_WORKSPACE_RUN.guardrailChecks],
      opsEvalMetrics: [...TEST_AGENT_WORKSPACE_RUN.opsEvalMetrics],
    };
    const summary = buildTopBarSummary();

    const mergedRun = mergeWorkspaceRunTopBarSummary(existingRun, summary);

    expect(mergedRun).toEqual(
      expect.objectContaining({
        title: "Summary title from TopBar",
        status: "BLOCKED",
        environment: "PROD · eu-central-1",
        scope: "finance_write",
        tenant: "tenant: summary",
        currentStep: 6,
        totalSteps: 9,
      }),
    );
    expect(mergedRun.display).toEqual(
      expect.objectContaining({
        environmentChipText: "PROD · eu-central-1",
        scopeChipText: "finance_write",
        scopeLocked: false,
        tenantChipText: "tenant: summary",
        topBarTitle: "Summary TopBar title",
        statusText: "BLOCKED",
        progressLetters: ["p", "r", "v"],
        metricsText: summary.metricsText,
        approvalsText: "2 approvals pending",
        notificationAttentionCount: 7,
        runHeaderChipValues: {
          runId: "run · summary",
          path: "summary_agent → reviewer",
        },
      }),
    );
    expect(mergedRun.stages).toEqual([
      { id: "stage-plan-summary", label: "Plan", status: "DONE" },
      { id: "stage-validate-summary", label: "Validate", status: "ACTIVE" },
      { id: "stage-respond-summary", label: "Respond", status: "PENDING" },
    ]);
    expect(mergedRun.metrics).toEqual({
      ...existingRun.metrics,
      eventCount: 1024,
      p95Ms: 815,
      tokenCount: 9876,
      costUsd: 12.34,
    });
    expect(mergedRun.approval).toEqual({
      ...existingRun.approval,
      pendingCount: 2,
    });

    expect(mergedRun.trace).toBe(existingRun.trace);
    expect(mergedRun.evidence).toBe(existingRun.evidence);
    expect(mergedRun.memoryLedger).toBe(existingRun.memoryLedger);
    expect(mergedRun.events).toBe(existingRun.events);
    expect(mergedRun.traceEvents).toBe(existingRun.traceEvents);
    expect(mergedRun.evidenceSources).toBe(existingRun.evidenceSources);
    expect(mergedRun.guardrailChecks).toBe(existingRun.guardrailChecks);
    expect(mergedRun.opsEvalMetrics).toBe(existingRun.opsEvalMetrics);
  });

  it("uses TopBar summary scope lock as the backend metadata-derived value", () => {
    const existingRun = {
      ...TEST_AGENT_WORKSPACE_RUN,
      scope: "finance_ro",
      display: {
        ...TEST_AGENT_WORKSPACE_RUN.display,
        scopeChipText: "finance_ro",
        scopeLocked: true,
      },
    };
    const summary = buildTopBarSummary({
      scope: "finance_ro",
      display: {
        ...buildTopBarSummary().display,
        scopeChipText: "finance_ro",
        scopeLocked: false,
      },
    });

    const mergedRun = mergeWorkspaceRunTopBarSummary(existingRun, summary);

    expect(mergedRun.scope).toBe("finance_ro");
    expect(mergedRun.display?.scopeChipText).toBe("finance_ro");
    expect(mergedRun.display?.scopeLocked).toBe(false);
  });

  it("keeps existing metric values when summary labels are not parseable", () => {
    const summary = buildTopBarSummary({
      metricsText: {
        step: "step unknown",
        elapsed: "00:01:42",
        events: "∞ many",
        p95: "p95 unknown",
        tokens: "token many",
        cost: "$ unknown",
      },
    });

    const mergedRun = mergeWorkspaceRunTopBarSummary(
      TEST_AGENT_WORKSPACE_RUN,
      summary,
    );

    expect(mergedRun.currentStep).toBe(TEST_AGENT_WORKSPACE_RUN.currentStep);
    expect(mergedRun.totalSteps).toBe(TEST_AGENT_WORKSPACE_RUN.totalSteps);
    expect(mergedRun.metrics).toEqual(TEST_AGENT_WORKSPACE_RUN.metrics);
  });
});
