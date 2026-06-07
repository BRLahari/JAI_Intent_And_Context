import type { CSSProperties } from "react";
import type { WorkspaceTheme } from "../theme";
import type { AgentWorkspaceRun } from "../types";

type NormalizedGuardrailStatus = "pass" | "warn" | "warning" | "failed";

// Accept both `warn` and `warning` for backend compatibility.
function normalizeGuardrailStatus(
  status: string,
): NormalizedGuardrailStatus | null {
  const normalized = status.toLowerCase();

  if (
    normalized === "pass" ||
    normalized === "warn" ||
    normalized === "warning" ||
    normalized === "failed"
  ) {
    return normalized;
  }

  if (normalized === "error") {
    return "failed";
  }

  return null;
}

function isWarningOrFailure(status: string): boolean {
  const normalized = normalizeGuardrailStatus(status);
  return (
    normalized === "warn" || normalized === "warning" || normalized === "failed"
  );
}

function getStatusBadgeStyle(
  status: string,
  theme: WorkspaceTheme,
): CSSProperties {
  const normalized = normalizeGuardrailStatus(status);

  if (normalized === "failed") {
    return {
      borderColor: theme.error,
      color: theme.error,
      backgroundColor: theme.surfaceError,
    };
  }

  if (normalized === "warn" || normalized === "warning") {
    return {
      borderColor: theme.warning,
      color: theme.warning,
      backgroundColor: theme.surfaceWarning,
    };
  }

  return {
    borderColor: theme.success,
    color: theme.success,
    backgroundColor: theme.surfaceGreen,
  };
}

function StatusBadge({
  status,
  theme,
}: {
  status: string;
  theme: WorkspaceTheme;
}) {
  return (
    <span
      className="inline-flex rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase"
      style={getStatusBadgeStyle(status, theme)}
    >
      {status}
    </span>
  );
}

type TraceGuardrailsViewProps = {
  run: AgentWorkspaceRun;
  theme: WorkspaceTheme;
  isLoading?: boolean;
  error?: Error | string | null;
  onRetry?: () => void;
};

function getErrorMessage(error: Error | string | null | undefined) {
  if (error instanceof Error) {
    return error.message || "Failed to load guardrails.";
  }

  return error || "Failed to load guardrails.";
}

export function TraceGuardrailsView({
  run,
  theme,
  isLoading = false,
  error = null,
  onRetry,
}: TraceGuardrailsViewProps) {
  const checks = run.guardrailChecks ?? [];
  const events = run.guardrailEvents ?? [];
  const summaryStatus = normalizeGuardrailStatus(run.guardrails?.status ?? "");
  const hasUsableSummary =
    !!summaryStatus &&
    Number.isFinite(run.guardrails?.passed) &&
    Number.isFinite(run.guardrails?.total);
  const warningsFailures = [...checks, ...events].filter((item) =>
    isWarningOrFailure(item.status),
  ).length;
  const hasError = error !== null && error !== undefined;

  if (isLoading) {
    return (
      <div
        className="h-full min-h-0 overflow-auto px-3 py-2 text-xs"
        data-testid="trace-guardrails-loading"
        style={{ color: theme.textSecondary }}
      >
        Loading guardrails...
      </div>
    );
  }

  if (hasError) {
    return (
      <div
        className="h-full min-h-0 overflow-auto px-3 py-2 text-xs"
        data-testid="trace-guardrails-error"
        style={{ color: theme.textSecondary }}
      >
        <div className="flex items-center gap-3">
          <p style={{ color: theme.error }}>{getErrorMessage(error)}</p>
          <button
            type="button"
            className="rounded-full border px-3 py-1 text-xs font-semibold"
            onClick={() => onRetry?.()}
            style={{
              borderColor: theme.error,
              color: theme.error,
              backgroundColor: theme.surfaceError,
            }}
          >
            Retry
          </button>
        </div>
      </div>
    );
  }

  if (!hasUsableSummary && checks.length === 0 && events.length === 0) {
    return (
      <div
        className="h-full min-h-0 overflow-auto px-3 py-2 text-xs"
        style={{ color: theme.textSecondary }}
      >
        No guardrail checks or events recorded.
      </div>
    );
  }

  const summaryCards = [
    {
      label: "Status",
      value: hasUsableSummary ? run.guardrails.status : "—",
      status: hasUsableSummary ? run.guardrails.status : undefined,
    },
    { label: "Passed", value: hasUsableSummary ? run.guardrails.passed : "—" },
    { label: "Total", value: hasUsableSummary ? run.guardrails.total : "—" },
    { label: "Warnings/Failures", value: warningsFailures },
  ];

  return (
    <div
      className="h-full min-h-0 overflow-auto px-3 py-2 text-xs"
      style={{ color: theme.textSecondary }}
    >
      <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
        {summaryCards.map((card) => (
          <div
            key={card.label}
            className="rounded border p-2"
            style={{
              borderColor: theme.panelBorder,
              backgroundColor: theme.surfaceBase,
            }}
          >
            <p
              className="text-xs uppercase tracking-wide"
              style={{ color: theme.textTertiary }}
            >
              {card.label}
            </p>
            <div
              className="mt-1 text-sm font-semibold"
              style={{ color: theme.textPrimary }}
            >
              {card.status ? (
                <StatusBadge status={card.status} theme={theme} />
              ) : (
                card.value
              )}
            </div>
          </div>
        ))}
      </div>

      <div className="mt-3 grid gap-3 lg:grid-cols-2">
        <section
          className="rounded border p-3"
          style={{
            borderColor: theme.panelBorder,
            backgroundColor: theme.surfaceBase,
          }}
        >
          <h3
            className="text-xs font-semibold uppercase tracking-wide"
            style={{ color: theme.textTertiary }}
          >
            Checks
          </h3>
          {checks.length ? (
            <div className="mt-2 space-y-2">
              {checks.map((check) => (
                <div
                  key={check.id}
                  className="rounded border p-2"
                  style={{
                    borderColor: theme.panelBorder,
                    backgroundColor: theme.surfaceMuted,
                  }}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p
                        className="font-mono text-[10px]"
                        style={{ color: theme.textTertiary }}
                      >
                        {check.id}
                      </p>
                      <p
                        className="mt-0.5 font-medium"
                        style={{ color: theme.textPrimary }}
                      >
                        {check.name}
                      </p>
                    </div>
                    <StatusBadge status={check.status} theme={theme} />
                  </div>
                  <p className="mt-1" style={{ color: theme.textSecondary }}>
                    {check.detail}
                  </p>
                </div>
              ))}
            </div>
          ) : (
            <p className="mt-2" style={{ color: theme.textTertiary }}>
              No guardrail checks recorded.
            </p>
          )}
        </section>

        <section
          className="rounded border p-3"
          style={{
            borderColor: theme.panelBorder,
            backgroundColor: theme.surfaceBase,
          }}
        >
          <h3
            className="text-xs font-semibold uppercase tracking-wide"
            style={{ color: theme.textTertiary }}
          >
            Events
          </h3>
          {events.length ? (
            <div className="mt-2 space-y-2">
              {events.map((event) => (
                <div
                  key={event.id}
                  className="rounded border p-2"
                  style={{
                    borderColor: theme.panelBorder,
                    backgroundColor: theme.surfaceMuted,
                  }}
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className="font-mono text-[10px]"
                      style={{ color: theme.textTertiary }}
                    >
                      {event.id}
                    </span>
                    <span style={{ color: theme.textTertiary }}>
                      {event.timestamp}
                    </span>
                    <span
                      className="font-mono text-[10px]"
                      style={{ color: theme.textSecondary }}
                    >
                      {event.checkId}
                    </span>
                    <StatusBadge status={event.status} theme={theme} />
                  </div>
                  <p className="mt-1" style={{ color: theme.textPrimary }}>
                    {event.message}
                  </p>
                </div>
              ))}
            </div>
          ) : (
            <p className="mt-2" style={{ color: theme.textTertiary }}>
              No guardrail events recorded.
            </p>
          )}
        </section>
      </div>
    </div>
  );
}
