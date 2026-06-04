import type {
  WorkspaceLatencySample,
  WorkspaceOpsEvalMetric,
  WorkspaceOpsMetricRead,
  WorkspaceOpsSignal,
  WorkspaceRegressionWatch,
} from "@/controllers/API/queries/workspace";
import type { WorkspaceTheme } from "../../theme";
import type { AgentWorkspaceRun, RunMetrics } from "../../types";
import {
  isPresent,
  KeyValueGrid,
  MainPanelState,
  PanelCard,
  stringifyPanelValue,
} from "./shared";

export type MainOpsRegressionWatchItem = {
  id: string;
  label: string;
  status: "pass" | "warning" | "failed";
  detail?: string;
};

export type MainOpsPanelData = {
  metrics?:
    | RunMetrics
    | WorkspaceOpsMetricRead[]
    | Array<{ id: string; label: string; value: string | number }>;
  evalMetrics?: WorkspaceOpsEvalMetric[];
  opsEvalMetrics?: WorkspaceOpsEvalMetric[];
  signals?: WorkspaceOpsSignal[];
  opsSignals?: WorkspaceOpsSignal[];
  latencySamples?: WorkspaceLatencySample[];
  regressionWatch?: MainOpsRegressionWatchItem[] | WorkspaceRegressionWatch;
};

type MainOpsPanelProps = MainOpsPanelData & {
  run?: AgentWorkspaceRun;
  theme: WorkspaceTheme;
  data?: MainOpsPanelData;
  isLoading?: boolean;
  error?: Error | string | null;
  onRetry?: () => void;
};

function metricItems(metrics?: MainOpsPanelData["metrics"]) {
  if (!metrics) {
    return [];
  }

  if (Array.isArray(metrics)) {
    return metrics.map((metric) => ({
      label: "label" in metric ? metric.label : metric.name,
      value: metric.value,
    }));
  }

  return [
    { label: "p95", value: `${metrics.p95Ms} ms` },
    { label: "tokens", value: metrics.tokenCount },
    { label: "cost", value: `$${metrics.costUsd.toFixed(2)}` },
    { label: "events", value: metrics.eventCount },
    { label: "retries", value: metrics.retryCount },
    { label: "spikes", value: metrics.spikeCount },
    { label: "budget", value: metrics.budgetUsedLabel },
  ];
}

function statusColor(status: string, theme: WorkspaceTheme) {
  if (status === "failed") {
    return theme.error;
  }

  if (status === "warning") {
    return theme.warning;
  }

  return theme.success;
}

export function MainOpsPanel({
  run,
  theme,
  data,
  isLoading,
  error,
  onRetry,
  metrics,
  evalMetrics,
  opsEvalMetrics,
  signals,
  latencySamples,
  regressionWatch,
  opsSignals,
}: MainOpsPanelProps) {
  const resolvedMetrics = data?.metrics ?? metrics ?? run?.metrics;
  const resolvedEvalMetrics =
    data?.evalMetrics ??
    data?.opsEvalMetrics ??
    evalMetrics ??
    opsEvalMetrics ??
    run?.opsEvalMetrics ??
    [];
  const resolvedSignals =
    data?.signals ?? data?.opsSignals ?? signals ?? opsSignals ?? [];
  const resolvedLatencySamples =
    data?.latencySamples ?? latencySamples ?? run?.latencySamples ?? [];
  const regressionWatchValue = data?.regressionWatch ?? regressionWatch;
  const resolvedRegressionWatch = Array.isArray(regressionWatchValue)
    ? regressionWatchValue
    : regressionWatchValue
      ? [
          {
            id: "regression-watch",
            label: regressionWatchValue.label,
            status: regressionWatchValue.openCount > 0 ? "warning" : "pass",
            detail: `${regressionWatchValue.openCount} open`,
          } satisfies MainOpsRegressionWatchItem,
        ]
      : [];
  const resolvedMetricItems = metricItems(resolvedMetrics);
  const hasData =
    resolvedMetricItems.length > 0 ||
    resolvedEvalMetrics.length > 0 ||
    resolvedSignals.length > 0 ||
    resolvedLatencySamples.length > 0 ||
    resolvedRegressionWatch.length > 0;

  return (
    <MainPanelState
      title="Ops"
      loadingLabel="Loading operational signals..."
      emptyLabel="Metrics, eval metrics, signals, latency samples, and regression watch data will appear here when available."
      theme={theme}
      isLoading={isLoading}
      error={error}
      onRetry={onRetry}
      hasData={hasData}
      testId="main-ops-panel"
    >
      <div className="space-y-3">
        <PanelCard
          title="Metrics"
          theme={theme}
          testId="main-ops-panel-metrics"
        >
          {resolvedMetricItems.length ? (
            <KeyValueGrid items={resolvedMetricItems} theme={theme} />
          ) : (
            <p style={{ color: theme.textTertiary }}>No metrics recorded.</p>
          )}
        </PanelCard>

        <PanelCard
          title="Eval health"
          theme={theme}
          testId="main-ops-panel-eval-metrics"
        >
          {resolvedEvalMetrics.length ? (
            <div className="space-y-2">
              {resolvedEvalMetrics.map((metric) => (
                <div
                  key={metric.id}
                  className="grid grid-cols-[1fr_70px_70px] gap-3"
                >
                  <span style={{ color: theme.textPrimary }}>
                    {metric.name}
                  </span>
                  <span
                    className="text-right"
                    style={{ color: theme.textSecondary }}
                  >
                    {metric.score}
                  </span>
                  <span
                    className="text-right"
                    style={{ color: statusColor(metric.status, theme) }}
                  >
                    {metric.status}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <p style={{ color: theme.textTertiary }}>
              No eval metrics recorded.
            </p>
          )}
        </PanelCard>

        <PanelCard
          title="Signals"
          theme={theme}
          testId="main-ops-panel-signals"
        >
          {resolvedSignals.length ? (
            <div className="space-y-1.5">
              {resolvedSignals.map((signal) => (
                <div key={signal.id} className="flex justify-between gap-3">
                  <span style={{ color: theme.textTertiary }}>
                    {signal.label}
                  </span>
                  <span
                    style={{
                      color:
                        signal.tone === "warning"
                          ? theme.warning
                          : theme.textPrimary,
                    }}
                  >
                    {signal.value}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <p style={{ color: theme.textTertiary }}>
              No ops signals recorded.
            </p>
          )}
        </PanelCard>

        <PanelCard
          title="Latency samples"
          theme={theme}
          testId="main-ops-panel-latency-samples"
        >
          {resolvedLatencySamples.length ? (
            <div className="space-y-2">
              {resolvedLatencySamples.map((sample) => (
                <div
                  key={sample.timestamp}
                  className="grid grid-cols-[80px_1fr_80px] gap-2"
                >
                  <span
                    className="font-mono"
                    style={{ color: theme.textTertiary }}
                  >
                    {sample.timestamp}
                  </span>
                  <span style={{ color: theme.textSecondary }}>
                    p50 {sample.p50Ms} ms
                  </span>
                  <span
                    className="text-right"
                    style={{ color: theme.textPrimary }}
                  >
                    p95 {sample.p95Ms} ms
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <p style={{ color: theme.textTertiary }}>
              No latency samples recorded.
            </p>
          )}
        </PanelCard>

        <PanelCard
          title="Regression watch"
          theme={theme}
          testId="main-ops-panel-regression-watch"
        >
          {resolvedRegressionWatch.length ? (
            <div className="space-y-2">
              {resolvedRegressionWatch.map((watch) => (
                <div key={watch.id} className="flex justify-between gap-3">
                  <div>
                    <p style={{ color: theme.textPrimary }}>{watch.label}</p>
                    {isPresent(watch.detail) ? (
                      <p style={{ color: theme.textTertiary }}>
                        {watch.detail}
                      </p>
                    ) : null}
                  </div>
                  <span style={{ color: statusColor(watch.status, theme) }}>
                    {stringifyPanelValue(watch.status)}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <p style={{ color: theme.textTertiary }}>
              No regression watch items recorded.
            </p>
          )}
        </PanelCard>
      </div>
    </MainPanelState>
  );
}
