import type { LucideIcon } from "lucide-react";
import {
  AlertTriangle,
  BookOpen,
  Brain,
  Check,
  ChevronDown,
  ChevronRight,
  CircleDot,
  MessageSquare,
  Play,
  Save,
  ShieldCheck,
  UserCheck,
} from "lucide-react";
import { useState } from "react";

import type {
  TraceActivity,
  TraceActivityKind,
  TraceActivityStep,
  TraceActivityTone,
} from "@/features/agent-workspace/normalizers/normalizeTraceActivity";
import type { WorkspaceTheme } from "../theme";

const KIND_ICONS: Record<TraceActivityKind, LucideIcon> = {
  received: MessageSquare,
  started: Play,
  working: Brain,
  sources: BookOpen,
  checks: ShieldCheck,
  approval: UserCheck,
  memory: Save,
  answer: MessageSquare,
  done: Check,
  failed: AlertTriangle,
  other: CircleDot,
};

const toneColor = (tone: TraceActivityTone, theme: WorkspaceTheme) => {
  switch (tone) {
    case "success":
      return theme.success;
    case "warning":
      return theme.warning;
    case "error":
      return theme.error;
    case "active":
      return theme.traceBlue;
    default:
      return theme.textTertiary;
  }
};

/**
 * "2 prompts · 7 stages · 5.8s worked". The duration is time actually spent
 * working, so it is labelled "worked" once a session spans several prompts and
 * the wall-clock span would be mostly user idle time.
 */
function buildActivitySummaryLabel(activity: TraceActivity): string {
  const parts: string[] = [];
  if (activity.turnCount > 1) {
    parts.push(`${activity.turnCount} prompts`);
  }
  parts.push(
    `${activity.steps.length} ${activity.steps.length === 1 ? "stage" : "stages"}`,
  );
  if (activity.totalDurationLabel) {
    parts.push(
      activity.turnCount > 1
        ? `${activity.totalDurationLabel} worked`
        : activity.totalDurationLabel,
    );
  }
  return parts.join(" · ");
}

function ActivityStep({
  step,
  isLast,
  theme,
}: {
  step: TraceActivityStep;
  isLast: boolean;
  theme: WorkspaceTheme;
}) {
  const [isExpanded, setIsExpanded] = useState(false);
  const Icon = KIND_ICONS[step.kind];
  const accent = toneColor(step.tone, theme);
  const ChevronIcon = isExpanded ? ChevronDown : ChevronRight;

  return (
    <li className="relative pl-8" data-testid="trace-activity-step">
      {!isLast ? (
        <span
          aria-hidden="true"
          className="absolute left-[11px] top-6 bottom-0 w-px"
          style={{ backgroundColor: theme.panelBorder }}
        />
      ) : null}
      <span
        aria-hidden="true"
        className="absolute left-0 top-0.5 flex h-6 w-6 items-center justify-center rounded-full border"
        style={{
          backgroundColor: theme.surface,
          borderColor: accent,
          color: accent,
        }}
      >
        <Icon size={13} strokeWidth={2.2} />
      </span>

      <div className="pb-4">
        <div className="flex items-baseline justify-between gap-2">
          <p
            className="text-[13px] font-semibold leading-5"
            style={{ color: theme.textPrimary }}
          >
            {step.label}
          </p>
          {step.durationLabel ? (
            <span
              className="shrink-0 text-[11px] tabular-nums"
              style={{ color: theme.textTertiary }}
            >
              {step.durationLabel}
            </span>
          ) : null}
        </div>
        <p
          className="mt-0.5 text-[12px]"
          style={{ color: theme.textSecondary }}
        >
          {step.description}
        </p>

        <button
          type="button"
          aria-expanded={isExpanded}
          className="mt-1.5 flex items-center gap-1 text-[11px]"
          data-testid="trace-activity-step-toggle"
          onClick={() => setIsExpanded((previous) => !previous)}
          style={{ color: theme.textTertiary }}
        >
          <ChevronIcon size={12} />
          {isExpanded
            ? "Hide details"
            : `Details (${step.eventCount} ${step.eventCount === 1 ? "event" : "events"})`}
        </button>

        {isExpanded ? (
          <ul
            className="mt-2 space-y-1.5 rounded-md border p-2"
            data-testid="trace-activity-step-details"
            style={{
              backgroundColor: theme.surfaceMuted,
              borderColor: theme.panelBorder,
            }}
          >
            {step.details.map((detail) => (
              <li key={detail.id} className="text-[11px] leading-4">
                <span
                  className="mr-2 tabular-nums"
                  style={{ color: theme.textTertiary }}
                >
                  {detail.clockLabel}
                </span>
                <span style={{ color: theme.textPrimary }}>{detail.title}</span>
                {detail.detail ? (
                  <span className="ml-1" style={{ color: theme.textTertiary }}>
                    — {detail.detail}
                  </span>
                ) : null}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </li>
  );
}

export function TraceActivityView({
  activity,
  isLoading,
  theme,
}: {
  activity: TraceActivity;
  isLoading?: boolean;
  theme: WorkspaceTheme;
}) {
  if (isLoading) {
    return (
      <div className="space-y-2" data-testid="trace-activity-loading">
        {[0, 1, 2].map((item) => (
          <div
            key={item}
            className="h-12 animate-pulse rounded-md"
            style={{ backgroundColor: theme.surfaceMuted }}
          />
        ))}
      </div>
    );
  }

  if (activity.steps.length === 0) {
    return (
      <p
        className="text-[12px]"
        data-testid="trace-activity-empty"
        style={{ color: theme.textTertiary }}
      >
        Nothing has happened in this run yet.
      </p>
    );
  }

  return (
    <section data-testid="trace-activity">
      <header className="mb-3 flex items-baseline justify-between gap-2">
        <h3
          className="text-[13px] font-semibold"
          style={{ color: theme.textPrimary }}
        >
          What happened
        </h3>
        <p className="text-[11px]" style={{ color: theme.textTertiary }}>
          {buildActivitySummaryLabel(activity)}
        </p>
      </header>
      <ol>
        {activity.steps.map((step, index) => (
          <ActivityStep
            key={step.id}
            step={step}
            isLast={index === activity.steps.length - 1}
            theme={theme}
          />
        ))}
      </ol>
    </section>
  );
}
