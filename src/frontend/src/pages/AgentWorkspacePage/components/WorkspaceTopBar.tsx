import type { ConversationTokenUsageSummary } from "@/features/conversation/utils/conversationTokenUsage";
import { formatAgentWorkingTime } from "@/utils/format-agent-working-time";
import { formatTokenCount } from "@/utils/format-token-count";
import type { WorkspaceTheme } from "../theme";
import type { AgentWorkspaceRun, RunStage, StepStatus } from "../types";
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
const NOOP = () => {};
const TOKEN_METRIC_LABEL = "token";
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
function getStageStatus(stages: RunStage[], candidates: string[]): StepStatus {
  return (
    stages.find((stage) => candidates.includes(stage.label))?.status ??
    "PENDING"
  );
}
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

function getStageTone(theme: WorkspaceTheme, status: StepStatus) {
  if (status === "DONE")
    return {
      backgroundColor: theme.surfaceGreen,
      borderColor: "#a7f3d0",
      color: theme.success,
    };
  if (status === "ACTIVE")
    return {
      backgroundColor: theme.surfaceBlue,
      borderColor: theme.surfaceBlueBorder,
      color: theme.primaryStrong,
    };
  if (status === "BLOCKED")
    return {
      backgroundColor: theme.surfaceWarning,
      borderColor: theme.warningBorder,
      color: theme.warning,
    };
  return {
    backgroundColor: theme.pillBg,
    borderColor: theme.pillBorder,
    color: theme.textSecondary,
  };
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
  const normalizedStages = STAGE_LABEL_ORDER.map((stageLabel) => ({
    label: stageLabel,
    status: getStageStatus(run.stages, TOP_BAR_STAGE_TO_INTERNAL[stageLabel]),
  }));
  const isScopeLockBusy = isScopeLockUpdating || isScopeLockLoading;
  const usageWindowHours = usageWindowSummary?.windowHours ?? 24;
  const usageWindowTitle = `Total Agent working time in the last ${usageWindowHours} hours`;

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
          style={{
            backgroundColor: theme.surfaceBlue,
            borderColor: theme.surfaceBlueBorder,
            color: theme.primaryStrong,
          }}
          className="shrink-0 whitespace-nowrap"
        >
          {run.display?.environmentChipText ?? run.environment}
        </TopBarPill>
        <TopBarPill
          theme={theme}
          style={{
            backgroundColor: theme.surfaceGreen,
            borderColor: theme.pillBorder,
            color: theme.success,
          }}
          className="shrink-0 whitespace-nowrap"
        >
          <IconLock theme={theme} className="mr-1.5" />
          {run.display?.scopeChipText ?? run.scope}
        </TopBarPill>
        <TopBarPill theme={theme} className="shrink-0 whitespace-nowrap">
          {run.display?.tenantChipText ?? run.tenant}
        </TopBarPill>
        <TopBarDivider theme={theme} />
        <TopBarPill
          theme={theme}
          style={{
            backgroundColor: theme.surfaceBlue,
            borderColor: theme.surfaceBlueBorder,
            color: theme.primaryStrong,
            fontWeight: 600,
          }}
          className="shrink-0 whitespace-nowrap text-[11px]"
        >
          <StatusDot color={theme.primaryStrong} />
          {run.display?.statusText ?? run.status}
        </TopBarPill>
        {normalizedStages.map(({ label, status }) => (
          <TopBarPill
            key={label}
            theme={theme}
            className="h-5 shrink-0 whitespace-nowrap rounded px-1.5 text-[10px]"
            ariaLabel={`${label} stage, ${status.toLowerCase()}`}
            ariaCurrent={status === "ACTIVE" ? "step" : undefined}
            style={getStageTone(theme, status)}
          >
            {label}
          </TopBarPill>
        ))}
        <TopBarPill
          theme={theme}
          className="h-5 shrink-0 whitespace-nowrap rounded px-1.5 text-[10px]"
        >
          {run.display?.metricsText?.step ??
            `step ${run.currentStep}/${run.totalSteps}`}
        </TopBarPill>
        <TopBarPill
          theme={theme}
          className="h-5 shrink-0 whitespace-nowrap rounded px-1.5 text-[10px]"
        >
          {run.display?.metricsText?.elapsed ?? run.startedAt}
        </TopBarPill>
        <TopBarPill
          theme={theme}
          className="h-5 shrink-0 whitespace-nowrap rounded px-1.5 text-[10px]"
        >
          {run.display?.metricsText?.events ?? `∞ ${run.metrics.eventCount}`}
        </TopBarPill>
        <TopBarPill
          theme={theme}
          className="h-5 shrink-0 whitespace-nowrap rounded px-1.5 text-[10px]"
        >
          {run.display?.metricsText?.p95 ?? `p95 ${run.metrics.p95Ms}ms`}
        </TopBarPill>
        <TopBarPill
          theme={theme}
          className="h-5 shrink-0 whitespace-nowrap rounded px-1.5 text-[10px]"
        >
          {resolveTokenMetricText(run, sessionTokenUsage, usageWindowSummary)}
        </TopBarPill>
        <TopBarPill
          theme={theme}
          className="h-5 shrink-0 whitespace-nowrap rounded px-1.5 text-[10px]"
          ariaLabel={usageWindowTitle}
          title={usageWindowTitle}
        >
          {usageWindowSummary
            ? `agent ${formatAgentWorkingTime(usageWindowSummary.agentWorkingTimeMs)}`
            : "agent —"}
        </TopBarPill>
        <TopBarPill
          theme={theme}
          className="h-5 shrink-0 whitespace-nowrap rounded px-1.5 text-[10px]"
        >
          {run.display?.metricsText?.cost ?? `$ ${run.metrics.costUsd}`}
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
