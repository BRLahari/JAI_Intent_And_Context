import { WORKSPACE_TAB_LABELS } from "../constants";
import type { WorkspaceTheme } from "../theme";
import type {
  InspectorQuerySection,
  InspectorSessionState,
  LatencySample,
  NormalizedOps,
  OpsEvalMetric,
} from "../types";
import {
  InspectorSectionEmpty,
  InspectorSectionError,
  InspectorSectionSkeleton,
} from "./InspectorSectionState";

const OPS_SECTION_TITLE = WORKSPACE_TAB_LABELS.ops;
const LATENCY_SPIKE_RATIO = 1.25;

const getMetricTone = (
  status: OpsEvalMetric["status"] | undefined,
  theme: WorkspaceTheme,
) => {
  if (status === "failed") return theme.error;
  if (status === "warning") return theme.warning;
  return theme.success;
};

const getSignalTone = (
  tone: "default" | "success" | "warning" | undefined,
  theme: WorkspaceTheme,
) => {
  if (tone === "success") return theme.success;
  if (tone === "warning") return theme.warning;
  return theme.textPrimary;
};

const getLatencySummary = (latencySamples: LatencySample[]) => {
  const latestSample = latencySamples.at(-1);
  const previousSamples = latencySamples.slice(0, -1);
  const previousAverageP95 = previousSamples.length
    ? previousSamples.reduce((sum, sample) => sum + sample.p95Ms, 0) /
      previousSamples.length
    : undefined;
  const hasSpike =
    latestSample !== undefined &&
    previousAverageP95 !== undefined &&
    previousAverageP95 > 0 &&
    latestSample.p95Ms >= previousAverageP95 * LATENCY_SPIKE_RATIO;

  return { hasSpike, latestSample, previousAverageP95 };
};

const getTrendPolyline = (trendPoints: number[]) => {
  const maxTrendPoint = Math.max(...trendPoints, 1);

  return trendPoints
    .map((point, index) => {
      const x =
        trendPoints.length <= 1
          ? 60
          : 4 + (112 * index) / (trendPoints.length - 1);
      const y = 36 - (Math.max(0, point) / maxTrendPoint) * 28;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
};

export function OpsSection({
  section,
  theme,
  sessionState,
}: {
  section: InspectorQuerySection<NormalizedOps>;
  theme: WorkspaceTheme;
  sessionState?: InspectorSessionState;
}) {
  if (sessionState === "local-shell") {
    return (
      <InspectorSectionEmpty
        title="Local shell ops"
        message="Ops telemetry is unavailable in a local shell. Persist a run to inspect eval health, latency samples, and regression watch data."
        theme={theme}
      />
    );
  }

  if (section.isLoading) {
    return <InspectorSectionSkeleton title={OPS_SECTION_TITLE} theme={theme} />;
  }

  if (section.error) {
    return (
      <InspectorSectionError
        title={OPS_SECTION_TITLE}
        error={section.error}
        onRetry={section.onRetry}
        theme={theme}
      />
    );
  }

  if (!section.data) {
    return <InspectorSectionEmpty title={OPS_SECTION_TITLE} theme={theme} />;
  }

  const evalMetrics = section.data.evalMetrics;
  const signals = section.data.signals;
  const latencySamples = section.data.latencySamples;
  const regressionWatch = section.data.regressionWatch;
  const summary = section.data.summary;
  const trendPoints = regressionWatch?.trendPoints ?? [];
  const trendPolyline = getTrendPolyline(trendPoints);
  const { hasSpike, latestSample, previousAverageP95 } =
    getLatencySummary(latencySamples);

  return (
    <section className="space-y-3 text-xs">
      <article
        className="rounded-lg border p-4"
        style={{
          borderColor: theme.panelBorder,
          backgroundColor: theme.surface,
          boxShadow: theme.shadowSoft,
        }}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <h3
              className="text-[13px] font-semibold"
              style={{ color: theme.textPrimary }}
            >
              Ops summary
            </h3>
            <p className="mt-1" style={{ color: theme.textTertiary }}>
              {section.data.computedAt
                ? `Computed ${section.data.computedAt}`
                : "Ops freshness unavailable"}
            </p>
          </div>
          <span
            className="rounded-full px-2 py-1 text-[11px] font-semibold"
            style={{
              backgroundColor: theme.surfaceMuted,
              color: summary.spikeCount > 0 ? theme.warning : theme.success,
            }}
          >
            {summary.spikeCount > 0 ? "Latency watch" : "Stable"}
          </span>
        </div>
        <div
          className="mt-3 grid grid-cols-2 gap-2"
          aria-label="Ops summary metrics"
        >
          {[
            ["Retries", summary.retryCount.toString()],
            ["Latency spikes", summary.spikeCount.toString()],
            ["Events", summary.eventCount.toString()],
            ["Budget used", summary.budgetUsedLabel],
          ].map(([label, value]) => (
            <div
              key={label}
              className="rounded-md border px-3 py-2"
              style={{
                borderColor: theme.panelBorder,
                backgroundColor: theme.surfaceMuted,
              }}
            >
              <p
                className="text-[10px] uppercase tracking-[0.12em]"
                style={{ color: theme.textTertiary }}
              >
                {label}
              </p>
              <p
                className="mt-1 text-sm font-semibold"
                style={{ color: theme.textPrimary }}
              >
                {value}
              </p>
            </div>
          ))}
        </div>
      </article>
      <article
        className="rounded-lg border p-4"
        style={{
          borderColor: theme.surfaceErrorBorder,
          backgroundColor: theme.surface,
          boxShadow: theme.shadowSoft,
        }}
      >
        <h3
          className="text-[13px] font-semibold"
          style={{ color: theme.textPrimary }}
        >
          Eval health
        </h3>
        <div
          className="mt-2 h-px"
          style={{ backgroundColor: theme.panelBorder }}
        />
        {evalMetrics.length > 0 ? (
          <div className="mt-2 space-y-2">
            {evalMetrics.map((metric) => {
              const tone = getMetricTone(metric.status, theme);
              return (
                <div key={metric.id}>
                  <div className="flex justify-between gap-2">
                    <span style={{ color: theme.textPrimary }}>
                      {metric.name}
                    </span>
                    <span>
                      <span style={{ color: tone }}>
                        {metric.score.toFixed(2)}
                      </span>
                      <span style={{ color: theme.textTertiary }}>
                        {" "}
                        / {metric.threshold.toFixed(2)}
                      </span>
                    </span>
                  </div>
                  <div
                    className="mt-1 h-1 rounded-full"
                    style={{ backgroundColor: theme.surfaceMuted }}
                  >
                    <div
                      className="h-full rounded-full"
                      style={{
                        width: `${Math.max(0, Math.min(metric.score, 1)) * 100}%`,
                        backgroundColor: tone,
                      }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <p className="mt-2" style={{ color: theme.textTertiary }}>
            No eval health metrics reported for this run.
          </p>
        )}
      </article>
      <article
        className="rounded-lg border p-4"
        style={{
          borderColor: theme.panelBorder,
          backgroundColor: theme.surface,
          boxShadow: theme.shadowSoft,
        }}
      >
        <h3
          className="text-[13px] font-semibold"
          style={{ color: theme.textPrimary }}
        >
          Anomaly / loop signals
        </h3>
        <div
          className="mt-2 h-px"
          style={{ backgroundColor: theme.panelBorder }}
        />
        {signals.length > 0 ? (
          <div className="mt-2 space-y-1.5">
            {signals.map((item) => (
              <div key={item.id} className="flex justify-between gap-3">
                <span style={{ color: theme.textTertiary }}>{item.label}</span>
                <span style={{ color: getSignalTone(item.tone, theme) }}>
                  {item.value}
                </span>
              </div>
            ))}
          </div>
        ) : (
          <p className="mt-2" style={{ color: theme.textTertiary }}>
            No anomaly or loop signals reported for this run.
          </p>
        )}
      </article>
      <article
        className="rounded-lg border p-4"
        style={{
          borderColor: theme.panelBorder,
          backgroundColor: theme.surface,
          boxShadow: theme.shadowSoft,
        }}
      >
        <h3
          className="text-[13px] font-semibold"
          style={{ color: theme.textPrimary }}
        >
          Latency samples
        </h3>
        <div
          className="mt-2 h-px"
          style={{ backgroundColor: theme.panelBorder }}
        />
        {latencySamples.length > 0 ? (
          <div className="mt-2 space-y-2">
            <div className="flex items-end justify-between gap-3">
              <div>
                <p
                  className="text-[11px] uppercase tracking-[0.12em]"
                  style={{ color: theme.textTertiary }}
                >
                  Latest p95
                </p>
                <p
                  className="text-2xl font-semibold"
                  style={{
                    color: hasSpike ? theme.warning : theme.textPrimary,
                  }}
                >
                  {latestSample?.p95Ms ?? 0}ms
                </p>
              </div>
              <div className="text-right">
                <p
                  className="text-[11px] font-semibold"
                  style={{ color: hasSpike ? theme.warning : theme.success }}
                >
                  {hasSpike ? "Spike detected" : "No spike"}
                </p>
                <p
                  className="text-[11px]"
                  style={{ color: theme.textTertiary }}
                >
                  {previousAverageP95 !== undefined
                    ? `Baseline p95 ${Math.round(previousAverageP95)}ms`
                    : "Need more samples"}
                </p>
              </div>
            </div>
            <div className="space-y-1.5">
              {latencySamples.map((sample) => (
                <div
                  key={sample.timestamp}
                  className="grid grid-cols-[64px_1fr_70px] items-center gap-2"
                >
                  <span
                    className="font-mono text-[11px]"
                    style={{ color: theme.textTertiary }}
                  >
                    {sample.timestamp}
                  </span>
                  <span style={{ color: theme.textSecondary }}>
                    p50 {sample.p50Ms}ms
                  </span>
                  <span
                    className="text-right font-medium"
                    style={{ color: theme.textPrimary }}
                  >
                    p95 {sample.p95Ms}ms
                  </span>
                </div>
              ))}
            </div>
          </div>
        ) : (
          <p className="mt-2" style={{ color: theme.textTertiary }}>
            No latency samples reported for this run.
          </p>
        )}
      </article>
      <article
        className="rounded-lg border p-4"
        style={{
          borderColor: theme.panelBorder,
          backgroundColor: theme.surface,
          boxShadow: theme.shadowSoft,
        }}
      >
        <h3
          className="text-[13px] font-semibold"
          style={{ color: theme.textPrimary }}
        >
          Regression watch
        </h3>
        <div
          className="mt-2 h-px"
          style={{ backgroundColor: theme.panelBorder }}
        />
        {regressionWatch ? (
          <div className="mt-2 flex items-end justify-between gap-4">
            <div>
              <p
                className="text-3xl font-semibold"
                style={{
                  color:
                    regressionWatch.openCount > 0
                      ? theme.warning
                      : theme.success,
                }}
              >
                {regressionWatch.openCount}
              </p>
              <p className="text-[11px]" style={{ color: theme.textTertiary }}>
                {regressionWatch.label}
              </p>
            </div>
            {trendPolyline ? (
              <svg viewBox="0 0 120 40" className="h-12 w-32">
                <polyline
                  points={trendPolyline}
                  fill="none"
                  stroke={
                    regressionWatch.openCount > 0
                      ? theme.warning
                      : theme.success
                  }
                  strokeWidth="2"
                />
              </svg>
            ) : null}
          </div>
        ) : (
          <p className="mt-2" style={{ color: theme.textTertiary }}>
            No regression watch data reported for this run.
          </p>
        )}
      </article>
    </section>
  );
}
