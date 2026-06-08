import type { WorkspaceTheme } from "../theme";
import type { InspectorOpsSectionData } from "../types";

const getMetricTone = (
  status: string | undefined,
  score: number,
  threshold: number,
  theme: WorkspaceTheme,
) => {
  if (status === "failed") return theme.error;
  if (status === "warning") return theme.warning;
  return score >= threshold ? theme.success : theme.error;
};

const getSignalTone = (
  tone: "default" | "success" | "warning" | undefined,
  theme: WorkspaceTheme,
) => {
  if (tone === "success") return theme.success;
  if (tone === "warning") return theme.warning;
  return theme.textPrimary;
};

export function OpsSection({
  data,
  theme,
}: {
  data: InspectorOpsSectionData;
  theme: WorkspaceTheme;
}) {
  const opsEvalMetrics = data.opsEvalMetrics ?? [];
  const opsSignals = data.opsSignals ?? [];
  const regressionWatch = data.regressionWatch;
  const trendPoints = regressionWatch?.trendPoints ?? [];
  const hasRegressionWatch = regressionWatch !== undefined;
  const maxTrendPoint = Math.max(...trendPoints, 1);
  const trendPolyline = trendPoints
    .map((point, index) => {
      const x =
        trendPoints.length <= 1
          ? 60
          : 4 + (112 * index) / (trendPoints.length - 1);
      const y = 36 - (Math.max(0, point) / maxTrendPoint) * 28;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  return (
    <section className="space-y-3 text-xs">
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
        {opsEvalMetrics.length > 0 ? (
          <div className="mt-2 space-y-2">
            {opsEvalMetrics.map((metric) => {
              const tone = getMetricTone(
                metric.status,
                metric.score,
                metric.threshold,
                theme,
              );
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
        {opsSignals.length > 0 ? (
          <div className="mt-2 space-y-1.5">
            {opsSignals.map((item) => (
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
          Regression watch
        </h3>
        <div
          className="mt-2 h-px"
          style={{ backgroundColor: theme.panelBorder }}
        />
        {hasRegressionWatch ? (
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
                {regressionWatch.label ?? "open regressions"}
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
