import type { WorkspaceRunTopBarResponse } from "@/controllers/API/queries/workspace";
import type { AgentWorkspaceRun, StepStatus } from "./types";

const asRunStatus = (value: unknown): AgentWorkspaceRun["status"] => {
  if (
    value === "RUNNING" ||
    value === "PENDING" ||
    value === "COMPLETED" ||
    value === "FAILED" ||
    value === "BLOCKED"
  ) {
    return value;
  }
  return "PENDING";
};

const asStepStatus = (value: unknown): StepStatus => {
  if (
    value === "DONE" ||
    value === "ACTIVE" ||
    value === "PENDING" ||
    value === "BLOCKED"
  ) {
    return value;
  }
  return "PENDING";
};

const parseWorkspaceRunTopBarNumber = (value?: string) => {
  if (!value) {
    return undefined;
  }

  // TopBar labels can contain digits before the value (for example,
  // `p95 815 ms`), so the final numeric token is the metric value.
  const matches = value
    .replaceAll(",", "")
    .replace(/\bp95\b/gi, "")
    .match(/-?\d+(?:\.\d+)?/g);
  const metricValue = matches?.at(-1);
  if (!metricValue) {
    return undefined;
  }

  const parsedValue = Number(metricValue);
  return Number.isFinite(parsedValue) ? parsedValue : undefined;
};

const parseWorkspaceRunTopBarStep = (value?: string) => {
  if (!value) {
    return undefined;
  }

  const match = value.match(/(\d+)\s*\/\s*(\d+)/);
  if (!match?.[1] || !match[2]) {
    return undefined;
  }

  const currentStep = Number(match[1]);
  const totalSteps = Number(match[2]);
  if (!Number.isFinite(currentStep) || !Number.isFinite(totalSteps)) {
    return undefined;
  }

  return { currentStep, totalSteps };
};

export const mergeWorkspaceRunTopBarSummary = (
  existingRun: AgentWorkspaceRun,
  summary: WorkspaceRunTopBarResponse,
): AgentWorkspaceRun => {
  const parsedStep = parseWorkspaceRunTopBarStep(summary.metricsText.step);
  const p95Ms = parseWorkspaceRunTopBarNumber(summary.metricsText.p95);
  const tokenCount = parseWorkspaceRunTopBarNumber(summary.metricsText.tokens);
  const costUsd = parseWorkspaceRunTopBarNumber(summary.metricsText.cost);
  const eventCount = parseWorkspaceRunTopBarNumber(summary.metricsText.events);

  return {
    ...existingRun,
    title: summary.title,
    status: asRunStatus(summary.status),
    environment: summary.environment,
    scope: summary.scope,
    tenant: summary.tenant,
    display: {
      ...existingRun.display,
      environmentChipText: summary.display.environmentChipText,
      scopeChipText: summary.display.scopeChipText,
      scopeLocked: summary.display.scopeLocked,
      tenantChipText: summary.display.tenantChipText,
      topBarTitle: summary.display.topBarTitle,
      statusText: summary.display.statusText,
      progressLetters: summary.display.progressLetters,
      metricsText: summary.metricsText,
      approvalsText: summary.display.approvalsText,
      notificationAttentionCount: summary.notificationSummary.attentionCount,
      runHeaderChipValues: summary.display.runHeaderChipValues,
    },
    currentStep: parsedStep?.currentStep ?? existingRun.currentStep,
    totalSteps: parsedStep?.totalSteps ?? existingRun.totalSteps,
    stages: summary.stages.map((stage) => ({
      id: stage.id,
      label: stage.label,
      status: asStepStatus(stage.status),
      taskLabel: existingRun.stages.find((task) => task.id === stage.id)
        ?.taskLabel,
    })),
    metrics: {
      ...existingRun.metrics,
      p95Ms: p95Ms ?? existingRun.metrics.p95Ms,
      tokenCount: tokenCount ?? existingRun.metrics.tokenCount,
      costUsd: costUsd ?? existingRun.metrics.costUsd,
      eventCount: eventCount ?? existingRun.metrics.eventCount,
    },
    approval: {
      ...existingRun.approval,
      pendingCount: summary.approvalSummary.pendingCount,
    },
  };
};
