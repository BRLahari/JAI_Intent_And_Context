import type { WorkspaceTheme } from "../theme";
import type {
  AgentWorkspaceRun,
  GuardrailCheck,
  GuardrailEvent,
  InspectorQuerySection,
  NormalizedGuardrails,
} from "../types";

const pillByStatus = {
  pass: { text: "pass", dot: "✓" },
  warn: { text: "warn", dot: "▲" },
  warning: { text: "warn", dot: "▲" },
  failed: { text: "fail", dot: "✕" },
} as const;

function StatusPill({
  status,
  theme,
}: {
  status: "pass" | "warn" | "warning" | "failed";
  theme: WorkspaceTheme;
}) {
  const isWarn = status === "warn" || status === "warning";
  const isFailed = status === "failed";
  const color = isFailed ? theme.error : isWarn ? theme.warning : theme.success;
  return (
    <span
      className="rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase"
      style={{ borderColor: color, color }}
    >
      {pillByStatus[status].text}
    </span>
  );
}

function GuardrailsStateCard({
  title,
  message,
  theme,
  testId,
  tone = "default",
  onRetry,
}: {
  title: string;
  message: string;
  theme: WorkspaceTheme;
  testId: string;
  tone?: "default" | "error";
  onRetry?: () => void;
}) {
  const titleColor = tone === "error" ? theme.error : theme.textTertiary;
  const borderColor =
    tone === "error" ? theme.surfaceErrorBorder : theme.panelBorder;

  return (
    <section
      className="rounded-lg border p-4 text-xs"
      data-testid={testId}
      style={{
        backgroundColor: theme.surface,
        borderColor,
        boxShadow: theme.shadowSoft,
      }}
    >
      <p
        className="text-[11px] font-semibold uppercase tracking-[0.12em]"
        style={{ color: titleColor }}
      >
        {title}
      </p>
      <p className="mt-2 text-sm" style={{ color: theme.textSecondary }}>
        {message}
      </p>
      {onRetry ? (
        <button
          type="button"
          className="mt-3 rounded-md px-3 py-1.5 text-xs font-semibold focus:outline-none focus:ring-2 focus:ring-offset-2"
          style={{
            backgroundColor: theme.primaryStrong,
            color: theme.pageBg,
            outlineColor: theme.primaryStrong,
          }}
          onClick={onRetry}
        >
          Retry
        </button>
      ) : null}
    </section>
  );
}

function GuardrailsSkeleton({ theme }: { theme: WorkspaceTheme }) {
  return (
    <section
      className="space-y-2 rounded-lg border p-4"
      data-testid="guardrails-section-loading"
      style={{
        backgroundColor: theme.surface,
        borderColor: theme.panelBorder,
        boxShadow: theme.shadowSoft,
      }}
      aria-label="Loading guardrails"
    >
      <div
        className="h-3 w-28 animate-pulse rounded-full"
        style={{ backgroundColor: theme.surfaceMuted }}
      />
      <div
        className="h-8 w-20 animate-pulse rounded-md"
        style={{ backgroundColor: theme.surfaceMuted }}
      />
      <div
        className="h-3 w-full animate-pulse rounded-full"
        style={{ backgroundColor: theme.surfaceMuted }}
      />
      <div
        className="h-3 w-2/3 animate-pulse rounded-full"
        style={{ backgroundColor: theme.surfaceMuted }}
      />
    </section>
  );
}

function getErrorMessage(error: Error | string | null | undefined) {
  if (typeof error === "string") {
    return error;
  }

  return error?.message || "Unable to load guardrails.";
}

function normalizeFallbackGuardrails(
  fallbackRun?: AgentWorkspaceRun,
): NormalizedGuardrails | undefined {
  if (!fallbackRun) {
    return undefined;
  }

  return {
    summary: fallbackRun.guardrails,
    checks: fallbackRun.guardrailChecks,
    events: fallbackRun.guardrailEvents,
  };
}

function hasGuardrailData({ checks, events }: NormalizedGuardrails) {
  return checks.length > 0 || events.length > 0;
}

const safeMetadataText = (value: unknown): string | undefined => {
  if (typeof value !== "string") {
    return undefined;
  }

  const trimmed = value.trim();
  if (!trimmed) {
    return undefined;
  }

  return trimmed.length > 80 ? `${trimmed.slice(0, 77)}…` : trimmed;
};

const getAllowedMetadata = (metadata?: Record<string, unknown>) => {
  const toolName = safeMetadataText(metadata?.toolName ?? metadata?.tool_name);
  const policyName = safeMetadataText(
    metadata?.policyName ?? metadata?.policy_name,
  );
  const componentName = safeMetadataText(
    metadata?.componentName ?? metadata?.component_name,
  );

  return [
    toolName ? `Tool: ${toolName}` : undefined,
    policyName ? `Policy: ${policyName}` : undefined,
    componentName ? `Component: ${componentName}` : undefined,
  ].filter((item): item is string => Boolean(item));
};

const formatEventTimestamp = (timestamp: string) => {
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) {
    return timestamp;
  }

  return date.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
};

const renderDetailWithMetadata = ({
  detail,
  metadata,
}: {
  detail?: string;
  metadata?: Record<string, unknown>;
}) => {
  const safeDetail = safeMetadataText(detail);
  const metadataLabels = getAllowedMetadata(metadata);

  if (!safeDetail && metadataLabels.length === 0) {
    return "—";
  }

  return [safeDetail, ...metadataLabels].filter(Boolean).join(" · ");
};

function renderCheckRow({
  check,
  index,
  checks,
  theme,
}: {
  check: GuardrailCheck;
  index: number;
  checks: GuardrailCheck[];
  theme: WorkspaceTheme;
}) {
  const isWarn = check.status === "warn" || check.status === "warning";
  const isFailed = check.status === "failed";
  const iconColor = isFailed
    ? theme.error
    : isWarn
      ? theme.warning
      : theme.success;
  const icon = isFailed ? "✕" : isWarn ? "▲" : "✓";

  return (
    <div key={check.id}>
      <div className="flex items-start justify-between gap-2 py-2">
        <div className="flex min-w-0 gap-2">
          <span className="mt-0.5 text-[11px]" style={{ color: iconColor }}>
            {icon}
          </span>
          <div className="min-w-0">
            <p className="text-[12px]" style={{ color: theme.textPrimary }}>
              {check.name}
            </p>
            <p className="text-[11px]" style={{ color: theme.textTertiary }}>
              {renderDetailWithMetadata({
                detail: check.detail,
                metadata: check.metadata,
              })}
            </p>
          </div>
        </div>
        <StatusPill status={check.status} theme={theme} />
      </div>
      {index < checks.length - 1 ? (
        <div className="h-px" style={{ backgroundColor: theme.panelBorder }} />
      ) : null}
    </div>
  );
}

function renderEventRow({
  event,
  index,
  events,
  theme,
}: {
  event: GuardrailEvent;
  index: number;
  events: GuardrailEvent[];
  theme: WorkspaceTheme;
}) {
  return (
    <div key={event.id}>
      <div className="grid min-w-0 grid-cols-1 gap-1 py-1.5 sm:grid-cols-[96px_minmax(0,1fr)] sm:gap-2">
        <time
          className="text-[11px] tabular-nums"
          dateTime={event.timestamp}
          title={event.timestamp}
          style={{ color: theme.textTertiary }}
        >
          {formatEventTimestamp(event.timestamp)}
        </time>
        <div className="min-w-0">
          <p
            className="whitespace-pre-wrap break-words text-[12px]"
            style={{ color: theme.textPrimary }}
          >
            {event.message}
          </p>
          <div className="mt-1 flex min-w-0 flex-wrap items-center gap-1.5 text-[10px]">
            <span
              className="min-w-0 max-w-full truncate"
              title={event.checkId}
              style={{ color: theme.textTertiary }}
            >
              {event.checkId}
            </span>
            {getAllowedMetadata(event.metadata).map((label) => (
              <span
                key={label}
                className="min-w-0 max-w-full truncate rounded-full border px-1.5 py-0.5"
                title={label}
                style={{
                  color: theme.textTertiary,
                  borderColor: theme.panelBorder,
                }}
              >
                {label}
              </span>
            ))}
            <span className="shrink-0">
              <StatusPill status={event.status} theme={theme} />
            </span>
          </div>
        </div>
      </div>
      {index < events.length - 1 ? (
        <div className="h-px" style={{ backgroundColor: theme.panelBorder }} />
      ) : null}
    </div>
  );
}

export function GuardrailsSection({
  section,
  theme,
  fallbackRun,
}: {
  section: InspectorQuerySection<NormalizedGuardrails>;
  theme: WorkspaceTheme;
  fallbackRun?: AgentWorkspaceRun;
}) {
  if (section.isLoading) {
    return <GuardrailsSkeleton theme={theme} />;
  }

  if (section.error) {
    return (
      <GuardrailsStateCard
        title="Guardrails"
        message={getErrorMessage(section.error)}
        theme={theme}
        testId="guardrails-section-error"
        tone="error"
        onRetry={section.onRetry}
      />
    );
  }

  const guardrails = section.data ?? normalizeFallbackGuardrails(fallbackRun);

  if (!guardrails) {
    return (
      <GuardrailsStateCard
        title="Local shell"
        message="Run data will appear after first execution."
        theme={theme}
        testId="guardrails-section-local-shell"
      />
    );
  }

  if (!hasGuardrailData(guardrails)) {
    const runStatus = fallbackRun?.status?.toLowerCase();
    return (
      <GuardrailsStateCard
        title="Guardrails"
        message={
          runStatus === "failed"
            ? "Guardrails are unavailable because the run failed before policy checks completed."
            : "No policies configured for this run."
        }
        theme={theme}
        testId="guardrails-section-empty"
      />
    );
  }

  const { summary, checks, events } = guardrails;
  const showPartialFailureWarning =
    fallbackRun?.status?.toLowerCase() === "failed";
  const statusColor =
    summary.status === "failed"
      ? theme.error
      : summary.status === "warning"
        ? theme.warning
        : theme.success;
  const statusBorder =
    summary.status === "failed"
      ? theme.surfaceErrorBorder
      : summary.status === "warning"
        ? theme.warningBorder
        : theme.successBorder;

  return (
    <section className="space-y-3 text-xs">
      {showPartialFailureWarning ? (
        <div
          className="rounded-lg border px-3 py-2 text-[12px]"
          style={{
            borderColor: theme.warningBorder,
            color: theme.warning,
            backgroundColor: theme.surface,
          }}
          data-testid="guardrails-section-partial-failure-warning"
        >
          Run failed after collecting partial observations.
        </div>
      ) : null}
      <article
        className="rounded-lg border p-4"
        style={{
          borderColor: statusBorder,
          backgroundColor: theme.surface,
          boxShadow: theme.shadowSoft,
        }}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <h3
              className="text-[14px] font-semibold"
              style={{ color: theme.textPrimary }}
            >
              Policy & Guardrail Center
            </h3>
            <p
              className="mt-2 text-2xl font-semibold"
              style={{ color: statusColor }}
            >
              {summary.passed}/{summary.total}
            </p>
            <p className="text-[11px]" style={{ color: theme.textTertiary }}>
              checks passing
            </p>
          </div>
          <div className="text-right">
            <span
              className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px]"
              style={{ borderColor: statusBorder, color: statusColor }}
            >
              <span
                className="h-1.5 w-1.5 rounded-full"
                style={{ backgroundColor: statusColor }}
              />
              {summary.status}
            </span>
          </div>
        </div>
      </article>

      <article
        className="rounded-lg border p-4"
        style={{
          borderColor: theme.panelBorder,
          backgroundColor: theme.surface,
          boxShadow: theme.shadowSoft,
        }}
      >
        <h4
          className="text-[13px] font-semibold"
          style={{ color: theme.textPrimary }}
        >
          Pre-action checks
        </h4>
        <div
          className="mt-2 h-px"
          style={{ backgroundColor: theme.panelBorder }}
        />
        {checks.length > 0 ? (
          checks.map((check, index) =>
            renderCheckRow({ check, index, checks, theme }),
          )
        ) : (
          <p className="py-3 text-[12px]" style={{ color: theme.textTertiary }}>
            No guardrail checks recorded.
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
        <div className="mb-2 flex items-center justify-between">
          <h4
            className="text-[13px] font-semibold"
            style={{ color: theme.textPrimary }}
          >
            Guardrail event feed
          </h4>
          <span
            className="text-[11px] uppercase"
            style={{ color: theme.textTertiary }}
          >
            live
          </span>
        </div>
        {events.length > 0 ? (
          events.map((event, index) =>
            renderEventRow({ event, index, events, theme }),
          )
        ) : (
          <p className="py-3 text-[12px]" style={{ color: theme.textTertiary }}>
            No guardrail events recorded.
          </p>
        )}
      </article>
    </section>
  );
}
