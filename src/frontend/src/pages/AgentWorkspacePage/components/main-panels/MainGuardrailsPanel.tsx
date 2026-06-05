import type {
  WorkspaceGuardrailCheckRead,
  WorkspaceGuardrailEventRead,
} from "@/controllers/API/queries/workspace";
import type { WorkspaceTheme } from "../../theme";
import type { AgentWorkspaceRun } from "../../types";
import { FieldList, isPresent, MainPanelState, PanelCard } from "./shared";

export type MainGuardrailsPanelData = {
  summary?: string;
  checks?: WorkspaceGuardrailCheckRead[];
  events?: WorkspaceGuardrailEventRead[];
  guardrails?: AgentWorkspaceRun["guardrails"];
  guardrailChecks?: WorkspaceGuardrailCheckRead[];
  guardrailEvents?: WorkspaceGuardrailEventRead[];
};

type MainGuardrailsPanelProps = MainGuardrailsPanelData & {
  run?: AgentWorkspaceRun;
  theme: WorkspaceTheme;
  data?: MainGuardrailsPanelData;
  isLoading?: boolean;
  error?: Error | string | null;
  onRetry?: () => void;
};

function statusColor(status: string, theme: WorkspaceTheme) {
  if (status === "failed") {
    return theme.error;
  }

  if (status === "warn" || status === "warning") {
    return theme.warning;
  }

  return theme.success;
}

export function MainGuardrailsPanel({
  run,
  theme,
  data,
  isLoading,
  error,
  onRetry,
  summary,
  checks,
  events,
  guardrails,
  guardrailChecks,
  guardrailEvents,
}: MainGuardrailsPanelProps) {
  const guardrailsSummary = data?.guardrails ?? guardrails ?? run?.guardrails;
  const resolvedSummary = data?.summary ?? summary;
  const resolvedChecks =
    data?.checks ??
    data?.guardrailChecks ??
    checks ??
    guardrailChecks ??
    run?.guardrailChecks ??
    [];
  const resolvedEvents =
    data?.events ??
    data?.guardrailEvents ??
    events ??
    guardrailEvents ??
    run?.guardrailEvents ??
    [];
  const hasData =
    isPresent(resolvedSummary) ||
    !!guardrailsSummary ||
    resolvedChecks.length > 0 ||
    resolvedEvents.length > 0;

  return (
    <MainPanelState
      title="Guardrails"
      loadingLabel="Loading guardrail checks..."
      emptyLabel="Guardrail summaries, checks, and events will appear here when available."
      theme={theme}
      isLoading={isLoading}
      error={error}
      onRetry={onRetry}
      hasData={hasData}
      testId="main-guardrails-panel"
    >
      <div className="space-y-3">
        <PanelCard
          title="Prompt security center"
          theme={theme}
          testId="main-guardrails-panel-summary"
        >
          {resolvedSummary ? (
            <p style={{ color: theme.textSecondary }}>{resolvedSummary}</p>
          ) : guardrailsSummary ? (
            <FieldList
              items={[
                { label: "Status", value: guardrailsSummary.status },
                { label: "Passed", value: guardrailsSummary.passed },
                { label: "Total", value: guardrailsSummary.total },
              ]}
              theme={theme}
            />
          ) : (
            <p style={{ color: theme.textTertiary }}>No summary provided.</p>
          )}
        </PanelCard>

        <PanelCard
          title="Checks"
          theme={theme}
          testId="main-guardrails-panel-checks"
        >
          {resolvedChecks.length ? (
            <div className="space-y-2">
              {resolvedChecks.map((check) => (
                <div
                  key={check.id}
                  className="rounded-md border p-3"
                  style={{
                    backgroundColor: theme.surfaceMuted,
                    borderColor: theme.panelBorder,
                  }}
                >
                  <div className="flex items-start justify-between gap-3">
                    <p
                      className="font-medium"
                      style={{ color: theme.textPrimary }}
                    >
                      {check.name}
                    </p>
                    <span
                      className="rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase"
                      style={{
                        borderColor: statusColor(check.status, theme),
                        color: statusColor(check.status, theme),
                      }}
                    >
                      {check.status}
                    </span>
                  </div>
                  <p className="mt-1" style={{ color: theme.textSecondary }}>
                    {check.detail ?? "—"}
                  </p>
                </div>
              ))}
            </div>
          ) : (
            <p style={{ color: theme.textTertiary }}>
              No guardrail checks recorded.
            </p>
          )}
        </PanelCard>

        <PanelCard
          title="Events"
          theme={theme}
          testId="main-guardrails-panel-events"
        >
          {resolvedEvents.length ? (
            <div className="space-y-2">
              {resolvedEvents.map((event) => (
                <div
                  key={event.id}
                  className="grid grid-cols-[88px_1fr_auto] gap-2"
                >
                  <span
                    className="font-mono"
                    style={{ color: theme.textTertiary }}
                  >
                    {event.createdAt ?? event.timestamp ?? "—"}
                  </span>
                  <span style={{ color: theme.textSecondary }}>
                    {event.message}
                  </span>
                  <span style={{ color: statusColor(event.status, theme) }}>
                    {event.status}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <p style={{ color: theme.textTertiary }}>
              No guardrail events recorded.
            </p>
          )}
        </PanelCard>
      </div>
    </MainPanelState>
  );
}
