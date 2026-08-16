import { useMemo, useState } from "react";

import { normalizeTraceActivity } from "@/features/agent-workspace/normalizers/normalizeTraceActivity";
import type { WorkspaceTheme } from "../theme";
import type {
  InspectorQuerySection,
  NormalizedTraceDetail,
  NormalizedTraceSummary,
  TraceEvent,
  TraceRetryGroup,
  TraceTimelineItem,
} from "../types";
import { TraceActivityView } from "./TraceActivityView";

function getErrorMessage(error?: Error | string | null) {
  if (!error) {
    return "Unable to load trace data.";
  }
  return typeof error === "string" ? error : error.message;
}

type TraceView = "simple" | "technical";

const VIEW_OPTIONS: { value: TraceView; label: string }[] = [
  { value: "simple", label: "Summary" },
  { value: "technical", label: "Technical" },
];

function ViewToggle({
  view,
  onViewChange,
  theme,
}: {
  view: TraceView;
  onViewChange: (next: TraceView) => void;
  theme: WorkspaceTheme;
}) {
  return (
    <div
      className="flex gap-1 rounded-md border p-0.5"
      data-testid="trace-view-toggle"
      role="group"
      aria-label="Trace detail level"
      style={{ borderColor: theme.panelBorder, backgroundColor: theme.pillBg }}
    >
      {VIEW_OPTIONS.map((option) => {
        const isActive = option.value === view;
        return (
          <button
            key={option.value}
            type="button"
            aria-pressed={isActive}
            className="flex-1 rounded px-2 py-1 text-[11px] font-medium"
            onClick={() => onViewChange(option.value)}
            style={{
              backgroundColor: isActive ? theme.activePanelBg : "transparent",
              color: isActive ? theme.textPrimary : theme.textTertiary,
            }}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}

function LoadingRows({ theme }: { theme: WorkspaceTheme }) {
  return (
    <div className="space-y-2" data-testid="trace-summary-loading">
      {[0, 1, 2].map((item) => (
        <div
          key={item}
          className="h-11 animate-pulse rounded-md"
          style={{ backgroundColor: theme.surfaceMuted }}
        />
      ))}
    </div>
  );
}

function EndpointError({
  title,
  error,
  onRetry,
  theme,
}: {
  title: string;
  error?: Error | string | null;
  onRetry?: () => void;
  theme: WorkspaceTheme;
}) {
  return (
    <article
      className="rounded-lg border p-4"
      data-testid="trace-summary-endpoint-error"
      style={{
        borderColor: theme.surfaceErrorBorder,
        backgroundColor: theme.surface,
        boxShadow: theme.shadowSoft,
      }}
    >
      <p
        className="text-[11px] font-semibold uppercase tracking-[0.12em]"
        style={{ color: theme.error }}
      >
        {title}
      </p>
      <p className="mt-2 text-[12px]" style={{ color: theme.textSecondary }}>
        {getErrorMessage(error)}
      </p>
      {onRetry ? (
        <button
          type="button"
          className="mt-3 rounded-md px-3 py-1.5 text-xs font-semibold"
          style={{
            backgroundColor: theme.primaryStrong,
            color: theme.pageBg,
          }}
          onClick={onRetry}
        >
          Retry
        </button>
      ) : null}
    </article>
  );
}

const asDisplayString = (value: string | undefined) =>
  typeof value === "string" && value.trim() ? value : "";

const isPresent = <T,>(value: T | null | undefined): value is T =>
  value !== null && value !== undefined;

function timelineItemFromRawEvent(
  event: TraceEvent,
  index: number,
): TraceTimelineItem | null {
  const tone =
    event.level === "error"
      ? "amber"
      : event.level === "warning"
        ? "amber"
        : "blue";

  const time = asDisplayString(event.timestamp);
  const title = asDisplayString(event.laneId);
  const detail = asDisplayString(event.message);

  if (!time && !title && !detail) {
    return null;
  }

  return {
    id: event.id || `trace-raw-fallback-${index}`,
    tone,
    time,
    title,
    detail,
    eventType: title || undefined,
    level: event.level,
  };
}

function RetryGroups({
  retryGroups,
  theme,
}: {
  retryGroups: TraceRetryGroup[];
  theme: WorkspaceTheme;
}) {
  if (retryGroups.length === 0) {
    return (
      <p className="text-[11px]" style={{ color: theme.textTertiary }}>
        No retry groups returned by trace endpoint.
      </p>
    );
  }

  return (
    <div className="space-y-2">
      {retryGroups.map((group) => (
        <div
          key={group.id}
          className="rounded-md border px-3 py-2"
          style={{ borderColor: theme.panelBorder }}
        >
          <div className="flex justify-between gap-3">
            <span className="font-medium" style={{ color: theme.textPrimary }}>
              {group.label}
            </span>
            <span style={{ color: theme.warning }}>{group.count}</span>
          </div>
          {group.reason ? (
            <p
              className="mt-1 text-[11px]"
              style={{ color: theme.textTertiary }}
            >
              {group.reason}
            </p>
          ) : null}
        </div>
      ))}
    </div>
  );
}

export function TraceSummarySection({
  summarySection,
  detailSection,
  theme,
  defaultView = "simple",
}: {
  summarySection: InspectorQuerySection<NormalizedTraceSummary>;
  detailSection: InspectorQuerySection<NormalizedTraceDetail>;
  theme: WorkspaceTheme;
  /** Which view opens first. Production defaults to the plain-language summary. */
  defaultView?: TraceView;
}) {
  const toneColor = (tone: "green" | "blue" | "amber") =>
    tone === "green"
      ? theme.success
      : tone === "amber"
        ? theme.warning
        : theme.traceBlue;

  const summaryTimeline = summarySection.data?.timeline ?? [];
  const fallbackTimeline =
    summaryTimeline.length === 0
      ? (detailSection.data?.rawEvents ?? [])
          .map(timelineItemFromRawEvent)
          .filter(isPresent)
      : [];
  const timelineRows =
    summaryTimeline.length > 0 ? summaryTimeline : fallbackTimeline;
  const handoffRows = summarySection.data?.handoffRows ?? [];
  const retryGroups = detailSection.data?.retryGroups ?? [];
  const timelineIsLoading =
    summarySection.isLoading ||
    (summaryTimeline.length === 0 && detailSection.isLoading);

  const [view, setView] = useState<TraceView>(defaultView);
  const activity = useMemo(
    () => normalizeTraceActivity(timelineRows),
    [timelineRows],
  );

  return (
    <section className="space-y-3 text-xs">
      <ViewToggle view={view} onViewChange={setView} theme={theme} />
      {summarySection.error ? (
        <EndpointError
          title="Trace summary endpoint"
          error={summarySection.error}
          onRetry={summarySection.onRetry}
          theme={theme}
        />
      ) : null}
      {detailSection.error ? (
        <EndpointError
          title="Trace detail endpoint"
          error={detailSection.error}
          onRetry={detailSection.onRetry}
          theme={theme}
        />
      ) : null}

      {view === "simple" ? (
        <article
          className="rounded-lg border p-4"
          style={{
            borderColor: theme.panelBorder,
            backgroundColor: theme.surface,
            boxShadow: theme.shadowSoft,
          }}
        >
          <TraceActivityView
            activity={activity}
            isLoading={timelineIsLoading}
            theme={theme}
          />
        </article>
      ) : null}

      {view === "simple" ? null : (
        <>
          <article
            className="rounded-lg border p-4"
            style={{
              borderColor: theme.successBorder,
              backgroundColor: theme.surface,
              boxShadow: theme.shadowSoft,
            }}
          >
            <h3
              className="text-[13px] font-semibold"
              style={{ color: theme.textPrimary }}
            >
              Trace · stage timeline
            </h3>
            <div
              className="mt-2 h-px"
              style={{ backgroundColor: theme.panelBorder }}
            />
            <div className="relative mt-2 space-y-2 pl-4">
              <span
                className="absolute left-[5px] top-0 h-full w-px"
                style={{ backgroundColor: theme.panelBorder }}
              />
              {timelineIsLoading ? <LoadingRows theme={theme} /> : null}
              {!timelineIsLoading && timelineRows.length === 0 ? (
                <p
                  className="text-[11px]"
                  style={{ color: theme.textTertiary }}
                >
                  No trace events recorded.
                </p>
              ) : null}
              {!timelineIsLoading
                ? timelineRows.map((item) => (
                    <div key={item.id} className="relative">
                      <span
                        className="absolute -left-[14px] top-1.5 h-2.5 w-2.5 rounded-full border"
                        style={{
                          backgroundColor: toneColor(item.tone),
                          borderColor: toneColor(item.tone),
                        }}
                      />
                      <p
                        className="text-[10px]"
                        style={{ color: theme.textTertiary }}
                      >
                        {item.time}
                      </p>
                      <p
                        className="text-[12px] font-medium"
                        style={{ color: theme.textPrimary }}
                      >
                        {item.title}
                      </p>
                      <p
                        className="text-[11px]"
                        style={{ color: theme.textTertiary }}
                      >
                        {item.detail}
                      </p>
                    </div>
                  ))
                : null}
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
            <h3
              className="text-[13px] font-semibold"
              style={{ color: theme.textPrimary }}
            >
              Handoff verification
            </h3>
            <div
              className="mt-2 h-px"
              style={{ backgroundColor: theme.panelBorder }}
            />
            <div className="mt-2 space-y-1.5">
              {summarySection.isLoading ? <LoadingRows theme={theme} /> : null}
              {!summarySection.isLoading && handoffRows.length === 0 ? (
                <p
                  className="text-[11px]"
                  style={{ color: theme.textTertiary }}
                >
                  No handoff data returned by trace summary endpoint.
                </p>
              ) : null}
              {!summarySection.isLoading
                ? handoffRows.map((item) => (
                    <div key={item.id} className="flex justify-between gap-3">
                      <span style={{ color: theme.textTertiary }}>
                        {item.label}
                      </span>
                      <span
                        style={{
                          color:
                            item.tone === "success"
                              ? theme.success
                              : item.tone === "warning"
                                ? theme.warning
                                : theme.textPrimary,
                        }}
                      >
                        {item.value}
                      </span>
                    </div>
                  ))
                : null}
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
            <h3
              className="text-[13px] font-semibold"
              style={{ color: theme.textPrimary }}
            >
              Retry groups
            </h3>
            <div
              className="mt-2 h-px"
              style={{ backgroundColor: theme.panelBorder }}
            />
            <div className="mt-2">
              {detailSection.isLoading ? (
                <LoadingRows theme={theme} />
              ) : (
                <RetryGroups retryGroups={retryGroups} theme={theme} />
              )}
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
            <div className="flex items-center justify-between gap-2">
              <h3
                className="text-[13px] font-semibold"
                style={{ color: theme.textPrimary }}
              >
                Audit replay
              </h3>
              {/* backend replay mutation contract not finalized */}
              <button
                type="button"
                aria-disabled="true"
                className="rounded border px-2 py-0.5 text-[11px] disabled:cursor-not-allowed disabled:opacity-60"
                style={{
                  borderColor: theme.panelBorder,
                  color: theme.textSecondary,
                }}
                disabled
                title="The backend replay mutation contract is not finalized."
              >
                ▷ Replay
              </button>
            </div>
            <p
              className="mt-2 text-[11px]"
              style={{ color: theme.textTertiary }}
            >
              Replay remains disabled until the backend replay mutation contract
              is finalized.
            </p>
          </article>
        </>
      )}
    </section>
  );
}
