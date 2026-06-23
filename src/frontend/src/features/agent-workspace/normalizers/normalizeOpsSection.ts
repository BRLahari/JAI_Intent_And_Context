import type { WorkspaceRunOpsResponse } from "@/controllers/API/queries/workspace/use-get-run-ops";
import type { AgentWorkspaceRun, NormalizedOps } from "../contracts/agentWorkspaceRun";

const asRecord = (value: unknown): Record<string, unknown> =>
  typeof value === "object" && value !== null
    ? (value as Record<string, unknown>)
    : {};

const asString = (value: unknown, fallback = "—") =>
  typeof value === "string" && value.trim().length ? value : fallback;

const asNumber = (value: unknown, fallback = 0) =>
  typeof value === "number" && Number.isFinite(value) ? value : fallback;

const asOpsStatus = (
  value: unknown,
): AgentWorkspaceRun["opsEvalMetrics"][number]["status"] => {
  if (value === "warning" || value === "failed") {
    return value;
  }
  return "pass";
};

const getOpsSummaryMetricValue = (
  summary: Record<string, unknown>,
  snakeName: string,
  camelName: string,
) => {
  const value = summary[snakeName] ?? summary[camelName];
  return value === undefined || value === null ? undefined : value;
};

const getOpsItemsMetricValue = (
  items: Array<{ name?: string; value?: unknown }> | undefined,
  snakeName: string,
  camelName: string,
) =>
  items?.find((item) => item.name === snakeName || item.name === camelName)
    ?.value;

const getOpsMetricValue = (
  opsResponse:
    | {
        summary?: Record<string, unknown> | null;
        items?: Array<{ name?: string; value?: unknown }>;
      }
    | null
    | undefined,
  snakeName: string,
  camelName: string,
) => {
  const summary = asRecord(opsResponse?.summary);
  const summaryValue = getOpsSummaryMetricValue(summary, snakeName, camelName);
  if (summaryValue !== undefined) {
    return summaryValue;
  }

  return getOpsItemsMetricValue(opsResponse?.items, snakeName, camelName);
};

const asOpsSignalTone = (
  value: unknown,
): NormalizedOps["signals"][number]["tone"] => {
  if (value === "success" || value === "warning") {
    return value;
  }
  return "default";
};

const DEFAULT_OPS_REGRESSION_WATCH = {
  openCount: 0,
  label: "open regressions",
  trendPoints: [] as unknown[],
};

export const normalizeOpsSection = (
  response: Partial<WorkspaceRunOpsResponse>,
): NormalizedOps => {
  const opsEvalMetrics = response.opsEvalMetrics ?? [];
  const opsSignals = response.opsSignals ?? [];
  const latencySamples = response.latencySamples ?? [];
  const regressionWatch =
    response.regressionWatch ?? DEFAULT_OPS_REGRESSION_WATCH;
  const summaryResponse = response.summary ?? {};
  const items = response.items ?? [];
  const opsMetricResponse = { summary: summaryResponse, items };

  return {
    evalMetrics: opsEvalMetrics.map((metric, index) => ({
      id: asString(metric.id, `ops-${index}`),
      name: asString(metric.name, "metric"),
      score: asNumber(metric.score),
      threshold: asNumber(metric.threshold),
      status: asOpsStatus(metric.status),
    })),
    signals: opsSignals.map((signal, index) => ({
      id: asString(signal.id, `ops-signal-${index}`),
      label: asString(signal.label, "signal"),
      value: asString(signal.value, "—"),
      tone: asOpsSignalTone(signal.tone),
    })),
    latencySamples: latencySamples.map((sample, index) => ({
      timestamp: asString(sample.timestamp, `sample-${index}`),
      p50Ms: asNumber(sample.p50Ms),
      p95Ms: asNumber(sample.p95Ms),
    })),
    regressionWatch: response.regressionWatch
      ? {
          openCount: asNumber(regressionWatch.openCount),
          label: asString(regressionWatch.label, "open regressions"),
          trendPoints: (regressionWatch.trendPoints ?? []).map((point) =>
            asNumber(point),
          ),
        }
      : null,
    summary: {
      retryCount: asNumber(
        getOpsMetricValue(opsMetricResponse, "retry_count", "retryCount"),
      ),
      spikeCount: asNumber(
        getOpsMetricValue(opsMetricResponse, "spike_count", "spikeCount"),
      ),
      eventCount: asNumber(
        getOpsMetricValue(opsMetricResponse, "event_count", "eventCount"),
      ),
      budgetUsedLabel: asString(
        getOpsMetricValue(
          opsMetricResponse,
          "budget_used_label",
          "budgetUsedLabel",
        ),
        "—",
      ),
    },
    computedAt: response.computedAt ?? null,
  };
};
