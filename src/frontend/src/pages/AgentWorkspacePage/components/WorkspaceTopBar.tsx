import { useEffect, useRef, useState } from "react";
import { WorkspaceStagePill } from "./WorkspaceStagePill";
import type { ConversationTokenUsageSummary } from "@/features/conversation/utils/conversationTokenUsage";
import { formatAgentWorkingTime } from "@/utils/format-agent-working-time";
import { formatTokenCount } from "@/utils/format-token-count";
import type { WorkspaceTheme } from "../theme";
import type { AgentWorkspaceRun } from "../types";
import {
  IconBell,
  IconButton,
  IconLock,
  IconShield,
  IconStopOutline,
  StatusDot,
  TopBarDivider,
  TopBarPill,
} from "./TopBarParts";

// WorkspaceTopBar is presentational only; sending, stopping, and API
// mutations must be managed by the parent component or a shared hook.
type WorkspaceTopBarProps = {
  run: AgentWorkspaceRun;
  theme: WorkspaceTheme;
  onRun?: () => void;
  onStop?: () => void;
  isRunDisabled?: boolean;
  isStopDisabled?: boolean;
  isStopLoading?: boolean;
  sessionTokenUsage?: ConversationTokenUsageSummary;
  usageWindowOnly?: boolean;
  dailyInteractionTimeMs?: number;
  tenMinuteTokens?: number;
  usageWindowSummary?: {
    totalTokens: number;
    agentWorkingTimeMs: number;
    windowHours: number;
    activeRunCount?: number;
    computedAt?: string;
  };
  isRunningPrompt?: boolean;
  approvalPendingCount?: number;
  notificationAttentionCount?: number;
  onRefresh?: () => void;
  isRefreshDisabled?: boolean;
  isRefreshing?: boolean;
  onToggleLock?: () => void;
  isScopeLockDisabled?: boolean;
  isScopeLockUpdating?: boolean;
  isScopeLockLoading?: boolean;
  onOpenApprovals?: () => void;
  isApprovalsDisabled?: boolean;
  onOpenNotifications?: () => void;
  isNotificationsDisabled?: boolean;
};
function labeledMetric(
  label: string,
  value: string | undefined,
  prefix?: RegExp,
) {
  const clean = value?.replace(prefix ?? /^$/, "").trim();
  return !clean || clean === "—" || clean === "-" ? "-" : clean;
}
const NOOP = () => {};
const TOKEN_METRIC_LABEL = "token";
// Display thresholds for accumulated tokens; these do not enforce a quota.
const TOKEN_USAGE_ELEVATED = 500_000;
const TOKEN_USAGE_HIGH = 1_000_000;
const STAGE_LABEL_ORDER = [
  "Plan",
  "Retrieve",
  "Reason",
  "Tool",
  "Validate",
  "Respond",
] as const;
const TOP_BAR_STAGE_TO_INTERNAL: Record<
  (typeof STAGE_LABEL_ORDER)[number],
  string[]
> = {
  Plan: ["Plan", "Intake"],
  Retrieve: ["Retrieve"],
  Reason: ["Reason"],
  Tool: ["Tool", "Actions"],
  Validate: ["Guardrails", "Validate"],
  Respond: ["Respond", "Approval"],
};
function formatTokenMetricText(
  count: number | null | undefined,
  { showZero = false }: { showZero?: boolean } = {},
): string {
  if (showZero && count === 0) {
    return `${TOKEN_METRIC_LABEL} 0`;
  }

  const formatted = formatTokenCount(count);
  return formatted ? `${TOKEN_METRIC_LABEL} ${formatted}` : "—";
}

function normalizeTokenMetricText(text: string): string {
  return text.replace(/^tok(?=\s)/i, TOKEN_METRIC_LABEL);
}

function resolveTokenMetricText(
  run: AgentWorkspaceRun,
  sessionTokenUsage?: ConversationTokenUsageSummary,
  usageWindowSummary?: WorkspaceTopBarProps["usageWindowSummary"],
): string {
  if (usageWindowSummary) {
    return formatTokenMetricText(usageWindowSummary.totalTokens, {
      showZero: true,
    });
  }

  if (sessionTokenUsage?.hasUsage && sessionTokenUsage.totalTokens > 0) {
    return formatTokenMetricText(sessionTokenUsage.totalTokens);
  }
  if (run.display?.metricsText?.tokens) {
    return normalizeTokenMetricText(run.display.metricsText.tokens);
  }
  if (run.metrics.tokenCount > 0) {
    return formatTokenMetricText(run.metrics.tokenCount);
  }
  return "—";
}

export function WorkspaceTopBar({
  run,
  theme,
  onRun,
  onStop,
  isRunDisabled = false,
  isStopDisabled = false,
  isStopLoading = false,
  sessionTokenUsage,
  usageWindowOnly = false,
  dailyInteractionTimeMs,
  usageWindowSummary,
  isRunningPrompt = false,
  approvalPendingCount,
  notificationAttentionCount,
  onRefresh,
  isRefreshDisabled = false,
  isRefreshing = false,
  onToggleLock,
  isScopeLockDisabled = false,
  isScopeLockUpdating = false,
  isScopeLockLoading = false,
  onOpenApprovals,
  isApprovalsDisabled = false,
  onOpenNotifications,
  isNotificationsDisabled = false,
}: WorkspaceTopBarProps) {
  const legacyNotificationAttentionCount =
    run.display?.unreadNotificationsCount;
  const notificationCount =
    notificationAttentionCount ??
    run.display?.notificationAttentionCount ??
    legacyNotificationAttentionCount ??
    0;
  const approvalsCount = approvalPendingCount ?? 0;
  const approvalsStatusLabel = `${approvalsCount} approval${
    approvalsCount === 1 ? "" : "s"
  } pending`;
  const approvalsLabel =
    approvalsCount === 0 ? "No approvals pending" : approvalsStatusLabel;
  const notificationItemsLabel = `${notificationCount} attention ${
    notificationCount === 1 ? "item" : "items"
  }`;
  const previousRun = useRef({ id: run.id, status: run.status });
  const [completedRunId, setCompletedRunId] = useState<string | null>(null);
  useEffect(() => {
    const previous = previousRun.current;
    previousRun.current = { id: run.id, status: run.status };
    if (
      previous.id === run.id &&
      (previous.status === "RUNNING" || previous.status === "BLOCKED") &&
      run.status === "COMPLETED"
    ) {
      setCompletedRunId(run.id);
      const timer = window.setTimeout(() => setCompletedRunId(null), 5000);
      return () => window.clearTimeout(timer);
    }
    setCompletedRunId(null);
  }, [run.id, run.status]);
  useEffect(() => {
    if (isRunningPrompt) setCompletedRunId(null);
  }, [isRunningPrompt]);
  const showCompletion =
    completedRunId === run.id && run.status === "COMPLETED";
  const hasLiveTask =
    isRunningPrompt ||
    ((run.status === "RUNNING" || run.status === "BLOCKED") &&
      run.stages.some(
        (stage) => stage.status === "ACTIVE" || stage.status === "BLOCKED",
      ));
  const visibleStages =
    showCompletion ||
    (hasLiveTask && (run.status === "RUNNING" || run.status === "BLOCKED"))
      ? run.stages
      : [];
  const normalizedStages = STAGE_LABEL_ORDER.map((stageLabel) => ({
    label: stageLabel,
    stages: visibleStages.filter((stage) =>
      TOP_BAR_STAGE_TO_INTERNAL[stageLabel].some(
        (candidate) => candidate.toLowerCase() === stage.label.toLowerCase(),
      ),
    ),
  }));
  const isScopeLockBusy = isScopeLockUpdating || isScopeLockLoading;
  const usageWindowHours = usageWindowSummary?.windowHours ?? 24;
  const usageWindowTitle =
    dailyInteractionTimeMs === undefined
      ? `Total Agent working time in the last ${usageWindowHours} hours`
      : "Time interacting with JAI today · resets at midnight IST";
  // Display thresholds for accumulated agent time, not limits or quotas.
  const activeHours =
    dailyInteractionTimeMs !== undefined
      ? dailyInteractionTimeMs / 3_600_000
      : usageWindowSummary
        ? usageWindowSummary.agentWorkingTimeMs / 3_600_000
        : undefined;
  const agentUsageLevel =
    activeHours === undefined
      ? undefined
      : activeHours >= (usageWindowHours * 2) / 3
        ? "High"
        : activeHours >= usageWindowHours / 3
          ? "Elevated"
          : "Normal";
  const agentUsageColor =
    agentUsageLevel === "High"
      ? theme.error
      : agentUsageLevel === "Elevated"
        ? theme.warning
        : theme.success;
  const tokenUsageLevel = !usageWindowSummary
    ? undefined
    : usageWindowSummary.totalTokens >= TOKEN_USAGE_HIGH
      ? "High"
      : usageWindowSummary.totalTokens >= TOKEN_USAGE_ELEVATED
        ? "Elevated"
        : "Normal";
  const tokenUsageColor =
    tokenUsageLevel === "High"
      ? theme.error
      : tokenUsageLevel === "Elevated"
        ? theme.warning
        : theme.success;
  const tokenUsageTitle = `Accumulated token consumption across all your runs in the last ${usageWindowHours} hours`;

  return (
    <header
      className="flex h-[44px] min-w-0 items-center gap-3 overflow-hidden px-4"
      style={{
        backgroundColor: theme.panelBg,
        borderBottom: `1px solid ${theme.panelBorder}`,
      }}
    >
      <div
        className="hide-scrollbar flex min-w-0 flex-1 items-center gap-2 overflow-x-auto text-[11px]"
        style={{ color: theme.textSecondary }}
        aria-label="Top bar run context"
      >
        <TopBarPill
          theme={theme}
          className="shrink-0 whitespace-nowrap"
          ariaLabel="Environment"
        >
          {labeledMetric(
            "Environment",
            run.display?.environmentChipText ?? run.environment,
          )}
        </TopBarPill>
        <TopBarPill
          theme={theme}
          className="shrink-0 whitespace-nowrap"
          ariaLabel="Scope"
        >
          <IconLock theme={theme} className="mr-1.5" />
          {labeledMetric("Scope", run.display?.scopeChipText ?? run.scope)}
        </TopBarPill>
        <TopBarPill
          theme={theme}
          className="shrink-0 whitespace-nowrap"
          ariaLabel="Tenant"
        >
          {labeledMetric("Tenant", run.display?.tenantChipText ?? run.tenant)}
        </TopBarPill>
        <TopBarDivider theme={theme} />
        <TopBarPill
          theme={theme}
          style={{
            backgroundColor: hasLiveTask ? theme.surfaceBlue : theme.pillBg,
            borderColor: hasLiveTask
              ? theme.surfaceBlueBorder
              : theme.pillBorder,
            color: hasLiveTask ? theme.primaryStrong : theme.textMuted,
            fontWeight: 600,
            ...(showCompletion
              ? {
                  backgroundColor: theme.surfaceGreen,
                  borderColor: theme.successBorder,
                  color: theme.success,
                }
              : {}),
          }}
          className="shrink-0 whitespace-nowrap text-[11px]"
        >
          {(showCompletion || hasLiveTask) && (
            <StatusDot
              color={showCompletion ? theme.success : theme.primaryStrong}
            />
          )}
          {showCompletion
            ? "COMPLETED"
            : hasLiveTask
              ? isRunningPrompt
                ? "RUNNING"
                : (run.display?.statusText ?? run.status)
              : "No task"}
        </TopBarPill>
        {normalizedStages.map(({ label, stages }) => (
          <WorkspaceStagePill
            key={label}
            label={label}
            stages={stages}
            runStatus={run.status}
            theme={theme}
          />
        ))}
        <TopBarPill
          theme={theme}
          className="h-5 shrink-0 whitespace-nowrap rounded px-1.5 text-[10px]"
        >
          {labeledMetric(
            "Steps",
            run.display?.metricsText?.step ??
              `${run.currentStep}/${run.totalSteps}`,
            /^step\s*/i,
          )}
        </TopBarPill>
        <TopBarPill
          theme={theme}
          className="h-5 shrink-0 whitespace-nowrap rounded px-1.5 text-[10px]"
        >
          {labeledMetric("Run time", run.display?.metricsText?.elapsed)}
        </TopBarPill>
        <TopBarPill
          theme={theme}
          className="h-5 shrink-0 whitespace-nowrap rounded px-1.5 text-[10px]"
        >
          {labeledMetric(
            "Events",
            run.display?.metricsText?.events ?? String(run.metrics.eventCount),
            /^∞\s*/,
          )}
        </TopBarPill>
        <TopBarPill
          theme={theme}
          className="h-5 shrink-0 whitespace-nowrap rounded px-1.5 text-[10px]"
        >
          {labeledMetric(
            "Latency (p95)",
            run.display?.metricsText?.p95 ??
              (run.metrics.p95Ms > 0 ? `${run.metrics.p95Ms}ms` : undefined),
            /^p95\s*/i,
          )}
        </TopBarPill>
        <TopBarPill
          theme={theme}
          className="h-5 shrink-0 whitespace-nowrap rounded px-1.5 text-[10px]"
          ariaLabel={tokenUsageTitle}
          title={
            usageWindowOnly
              ? `${tokenUsageTitle}. ${tokenUsageLevel ?? "Loading usage"}. Green: below 500,000. Amber: 500,000–999,999. Red: 1,000,000 or more. Display thresholds; usage refreshes every minute.`
              : tokenUsageTitle
          }
          style={
            usageWindowOnly && tokenUsageLevel
              ? {
                  color: tokenUsageColor,
                  backgroundColor:
                    tokenUsageLevel === "High"
                      ? theme.surfaceError
                      : tokenUsageLevel === "Elevated"
                        ? theme.surfaceWarning
                        : theme.surfaceGreen,
                  borderColor:
                    tokenUsageLevel === "High"
                      ? theme.surfaceErrorBorder
                      : tokenUsageLevel === "Elevated"
                        ? theme.warningBorder
                        : theme.successBorder,
                }
              : undefined
          }
        >
          {usageWindowOnly
            ? `Tokens · 24h ${usageWindowSummary ? formatTokenCount(usageWindowSummary.totalTokens) || "0" : "—"}`
            : resolveTokenMetricText(
                run,
                sessionTokenUsage,
                usageWindowSummary,
              )}
        </TopBarPill>
        <TopBarPill
          theme={theme}
          className="h-5 shrink-0 whitespace-nowrap rounded px-1.5 text-[10px]"
          ariaLabel={usageWindowTitle}
          title={`${usageWindowTitle}. ${dailyInteractionTimeMs !== undefined ? "This browser: counts send-to-response time only; idle tab time is excluded. " : ""}Green: below ${usageWindowHours / 3} hours; amber: ${usageWindowHours / 3}–${(usageWindowHours * 2) / 3} hours; red: ${(usageWindowHours * 2) / 3} hours or more. Display thresholds, not quotas.`}
          style={
            agentUsageLevel
              ? {
                  color: agentUsageColor,
                  backgroundColor:
                    agentUsageLevel === "High"
                      ? theme.surfaceError
                      : agentUsageLevel === "Elevated"
                        ? theme.surfaceWarning
                        : theme.surfaceGreen,
                  borderColor:
                    agentUsageLevel === "High"
                      ? theme.surfaceErrorBorder
                      : agentUsageLevel === "Elevated"
                        ? theme.warningBorder
                        : theme.successBorder,
                }
              : undefined
          }
        >
          {dailyInteractionTimeMs !== undefined
            ? `Agent active · Today ${formatAgentWorkingTime(dailyInteractionTimeMs)}`
            : usageWindowSummary
              ? `Agent active · ${usageWindowHours}h ${formatAgentWorkingTime(usageWindowSummary.agentWorkingTimeMs)}`
              : "Agent active · 24h Loading…"}
          {agentUsageLevel && (
            <span className="ml-1.5 inline-flex items-center gap-1 text-[9px] font-semibold">
              <span
                aria-hidden="true"
                className="inline-block size-1.5 rounded-full"
                style={{ backgroundColor: agentUsageColor }}
              />
              {agentUsageLevel}
            </span>
          )}
        </TopBarPill>
        <TopBarPill
          theme={theme}
          className="h-5 shrink-0 whitespace-nowrap rounded px-1.5 text-[10px]"
        >
          {labeledMetric(
            "Cost (USD)",
            run.display?.metricsText?.cost ??
              (run.metrics.costUsd > 0
                ? String(run.metrics.costUsd)
                : undefined),
            /^\$\s*/,
          )}
        </TopBarPill>
        <TopBarDivider theme={theme} />
      </div>

      <div
        className="flex shrink-0 items-center gap-1.5 text-[11px]"
        style={{ color: theme.textSecondary }}
      >
        <IconButton
          label={isRunningPrompt ? "Running…" : "Run prompt"}
          onClick={onRun ?? NOOP}
          disabled={isRunDisabled || isRunningPrompt}
          theme={theme}
          style={{
            backgroundColor: theme.surfaceBlue,
            borderColor: theme.surfaceBlueBorder,
            color: theme.primaryStrong,
          }}
        >
          ▶
        </IconButton>
        <IconButton
          label={isRefreshing ? "Refreshing run…" : "Refresh run"}
          onClick={onRefresh ?? NOOP}
          disabled={isRefreshDisabled || isRefreshing}
          theme={theme}
          ariaBusy={isRefreshing || undefined}
        >
          ↻
        </IconButton>
        <IconButton
          label={isScopeLockBusy ? "Updating scope lock…" : "Toggle scope lock"}
          onClick={onToggleLock ?? NOOP}
          disabled={isScopeLockDisabled || isScopeLockBusy}
          theme={theme}
          ariaBusy={isScopeLockBusy || undefined}
        >
          <IconLock theme={theme} />
        </IconButton>
        <IconButton
          label={isStopLoading ? "Stopping run…" : "Stop run"}
          onClick={onStop ?? NOOP}
          disabled={isStopDisabled}
          theme={theme}
          ariaBusy={isStopLoading || undefined}
          style={{
            backgroundColor: theme.surfaceError,
            borderColor: theme.surfaceErrorBorder,
            color: theme.error,
          }}
        >
          <IconStopOutline theme={theme} />
        </IconButton>
        <TopBarDivider theme={theme} />
        <button
          type="button"
          aria-label={`Open approvals, ${approvalsStatusLabel}`}
          onClick={onOpenApprovals ?? NOOP}
          disabled={isApprovalsDisabled || approvalsCount === 0}
          className="hidden h-6 shrink-0 items-center whitespace-nowrap rounded-md px-2 text-[10px] disabled:cursor-not-allowed disabled:opacity-70 lg:inline-flex"
          style={{
            backgroundColor:
              approvalsCount > 0 ? theme.surfaceWarning : theme.pillBg,
            border: `1px solid ${
              approvalsCount > 0 ? theme.warningBorder : theme.pillBorder
            }`,
            color: approvalsCount > 0 ? theme.warning : theme.textSecondary,
          }}
        >
          <IconShield theme={theme} />
          {approvalsLabel}
        </button>
        <button
          type="button"
          aria-label={`Open notifications, ${notificationItemsLabel}`}
          onClick={onOpenNotifications ?? NOOP}
          disabled={isNotificationsDisabled}
          className="relative inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md border disabled:cursor-not-allowed disabled:opacity-50"
          style={{
            borderColor: theme.pillBorder,
            backgroundColor: theme.pillBg,
            color: theme.textSecondary,
          }}
        >
          <IconBell theme={theme} />
          <span
            className="absolute -right-1 -top-1 inline-flex min-w-4 items-center justify-center rounded-full px-1 text-[9px] font-semibold"
            style={{ backgroundColor: "#ef4444", color: "#ffffff" }}
          >
            {notificationCount}
          </span>
        </button>
      </div>
    </header>
  );
}
