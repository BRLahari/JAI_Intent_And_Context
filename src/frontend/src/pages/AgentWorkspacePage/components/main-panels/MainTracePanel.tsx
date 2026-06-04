import type {
  WorkspaceTraceRawEvent,
  WorkspaceTraceRetryGroup,
  WorkspaceTraceSummaryTimelineItem,
} from "@/controllers/API/queries/workspace";
import type { WorkspaceTheme } from "../../theme";
import type {
  AgentWorkspaceRun,
  TraceEvent,
  TraceLane,
  TraceSegment,
  TraceTimelineItem,
} from "../../types";
import { isPresent, KeyValueGrid, MainPanelState, PanelCard } from "./shared";

export type MainTraceRetryGroup = WorkspaceTraceRetryGroup & {
  label: string;
  count: number;
};

export type MainTracePanelData = {
  summary?: string;
  summaryTimeline?: TraceTimelineItem[];
  apiSummaryTimeline?: WorkspaceTraceSummaryTimelineItem[];
  lanes?: TraceLane[];
  segments?: TraceSegment[];
  rawEventCount?: number;
  retryGroups?: MainTraceRetryGroup[];
  trace?: AgentWorkspaceRun["trace"];
  traceEvents?: TraceEvent[];
  rawEvents?: WorkspaceTraceRawEvent[];
  latencySamples?: AgentWorkspaceRun["latencySamples"];
  metrics?: AgentWorkspaceRun["metrics"];
};

type MainTracePanelProps = MainTracePanelData & {
  run?: AgentWorkspaceRun;
  theme: WorkspaceTheme;
  data?: MainTracePanelData;
  isLoading?: boolean;
  error?: Error | string | null;
  onRetry?: () => void;
};

function toneColor(
  tone: TraceSegment["tone"] | TraceTimelineItem["tone"],
  theme: WorkspaceTheme,
) {
  if (tone === "green") {
    return theme.traceGreen;
  }

  if (tone === "blue") {
    return theme.traceBlue;
  }

  if (tone === "red") {
    return theme.traceRed;
  }

  return theme.traceOrange;
}

export function MainTracePanel({
  run,
  theme,
  data,
  isLoading,
  error,
  onRetry,
  summary,
  summaryTimeline,
  lanes,
  segments,
  rawEventCount,
  retryGroups,
  trace,
  traceEvents,
  latencySamples,
  metrics,
}: MainTracePanelProps) {
  const resolvedTrace = data?.trace ?? trace ?? run?.trace;
  const resolvedSummary = data?.summary ?? summary;
  const resolvedSummaryTimeline =
    data?.summaryTimeline ?? summaryTimeline ?? [];
  const resolvedLanes = data?.lanes ?? lanes ?? resolvedTrace?.lanes ?? [];
  const resolvedSegments =
    data?.segments ?? segments ?? resolvedTrace?.segments ?? [];
  const resolvedTraceEvents =
    data?.traceEvents ?? traceEvents ?? run?.traceEvents ?? [];
  const resolvedMetrics = data?.metrics ?? metrics ?? run?.metrics;
  const resolvedLatencySamples =
    data?.latencySamples ?? latencySamples ?? run?.latencySamples ?? [];
  const resolvedRawEventCount =
    data?.rawEventCount ?? rawEventCount ?? resolvedTraceEvents.length;
  const resolvedRetryGroups = data?.retryGroups ?? retryGroups ?? [];
  const hasData =
    isPresent(resolvedSummary) ||
    resolvedSummaryTimeline.length > 0 ||
    resolvedLanes.length > 0 ||
    resolvedSegments.length > 0 ||
    resolvedTraceEvents.length > 0 ||
    resolvedRawEventCount > 0 ||
    resolvedRetryGroups.length > 0 ||
    resolvedLatencySamples.length > 0 ||
    !!resolvedMetrics;

  return (
    <MainPanelState
      title="Trace"
      loadingLabel="Loading run trace..."
      emptyLabel="Trace summaries, timelines, lanes, segments, raw events, and retry groups will appear here when available."
      theme={theme}
      isLoading={isLoading}
      error={error}
      onRetry={onRetry}
      hasData={hasData}
      testId="main-trace-panel"
    >
      <div className="space-y-3">
        <PanelCard
          title="Trace · stage timeline"
          theme={theme}
          testId="main-trace-panel-summary-timeline"
        >
          {resolvedSummary ? (
            <p className="mb-3" style={{ color: theme.textSecondary }}>
              {resolvedSummary}
            </p>
          ) : null}
          {resolvedSummaryTimeline.length ? (
            <div className="space-y-2">
              {resolvedSummaryTimeline.map((item) => (
                <div
                  key={item.id}
                  className="grid grid-cols-[70px_10px_1fr] gap-2"
                >
                  <span
                    className="font-mono"
                    style={{ color: theme.textTertiary }}
                  >
                    {item.time}
                  </span>
                  <span
                    className="mt-1.5 h-2.5 w-2.5 rounded-full"
                    style={{ backgroundColor: toneColor(item.tone, theme) }}
                  />
                  <span>
                    <span
                      className="font-medium"
                      style={{ color: theme.textPrimary }}
                    >
                      {item.title}
                    </span>
                    <span style={{ color: theme.textSecondary }}>
                      {" "}
                      — {item.detail}
                    </span>
                  </span>
                </div>
              ))}
            </div>
          ) : !resolvedSummary ? (
            <p style={{ color: theme.textTertiary }}>
              No summary timeline recorded.
            </p>
          ) : null}
        </PanelCard>

        <PanelCard
          title="Trace shape"
          theme={theme}
          testId="main-trace-panel-shape"
        >
          <KeyValueGrid
            items={[
              { label: "Lanes", value: resolvedLanes.length },
              { label: "Segments", value: resolvedSegments.length },
              { label: "Raw events", value: resolvedRawEventCount },
              { label: "Retry groups", value: resolvedRetryGroups.length },
            ]}
            theme={theme}
          />
          <div className="mt-3 grid gap-3 md:grid-cols-2">
            <div>
              <p
                className="mb-2 font-medium"
                style={{ color: theme.textPrimary }}
              >
                Lanes
              </p>
              {resolvedLanes.length ? (
                <div className="space-y-1.5">
                  {resolvedLanes.map((lane) => (
                    <div
                      key={lane.id}
                      className="rounded-md border px-2 py-1.5"
                      style={{
                        backgroundColor: theme.surfaceMuted,
                        borderColor: theme.panelBorder,
                        color: theme.textSecondary,
                      }}
                    >
                      {lane.label}
                    </div>
                  ))}
                </div>
              ) : (
                <p style={{ color: theme.textTertiary }}>No lanes recorded.</p>
              )}
            </div>
            <div>
              <p
                className="mb-2 font-medium"
                style={{ color: theme.textPrimary }}
              >
                Segments
              </p>
              {resolvedSegments.length ? (
                <div className="space-y-1.5">
                  {resolvedSegments.map((segment) => (
                    <div key={segment.id} className="flex items-center gap-2">
                      <span
                        className="h-2.5 w-2.5 rounded-full"
                        style={{
                          backgroundColor: toneColor(segment.tone, theme),
                        }}
                      />
                      <span style={{ color: theme.textSecondary }}>
                        {segment.id} · left {segment.left} · width{" "}
                        {segment.width}
                      </span>
                    </div>
                  ))}
                </div>
              ) : (
                <p style={{ color: theme.textTertiary }}>
                  No segments recorded.
                </p>
              )}
            </div>
          </div>
        </PanelCard>

        <PanelCard
          title="Retry groups"
          theme={theme}
          testId="main-trace-panel-retry-groups"
        >
          {resolvedRetryGroups.length ? (
            <div className="space-y-2">
              {resolvedRetryGroups.map((group) => (
                <div key={group.id} className="flex justify-between gap-3">
                  <div>
                    <p
                      className="font-medium"
                      style={{ color: theme.textPrimary }}
                    >
                      {group.label}
                    </p>
                    {group.reason ? (
                      <p style={{ color: theme.textTertiary }}>
                        {group.reason}
                      </p>
                    ) : null}
                  </div>
                  <span style={{ color: theme.warning }}>{group.count}</span>
                </div>
              ))}
            </div>
          ) : (
            <p style={{ color: theme.textTertiary }}>
              No retry groups recorded.
            </p>
          )}
        </PanelCard>
      </div>
    </MainPanelState>
  );
}
