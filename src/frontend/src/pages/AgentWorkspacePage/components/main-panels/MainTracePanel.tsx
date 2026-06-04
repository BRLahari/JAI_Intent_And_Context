import { TraceRawEvents } from "../TraceRawEvents";
import { TraceSummarySection } from "../TraceSummarySection";
import { TraceTimeline } from "../TraceTimeline";
import type { WorkspaceTheme } from "../../theme";
import type { AgentWorkspaceRun } from "../../types";
import { MainPanelState } from "./shared";

export type MainTracePanelData = Pick<
  AgentWorkspaceRun,
  "trace" | "traceEvents" | "latencySamples" | "metrics"
>;

type MainTracePanelProps = {
  run: AgentWorkspaceRun;
  theme: WorkspaceTheme;
  data?: MainTracePanelData;
  isLoading?: boolean;
  error?: Error | null;
  onRetry?: () => void;
};

export function MainTracePanel({
  run,
  theme,
  data,
  isLoading,
  error,
  onRetry,
}: MainTracePanelProps) {
  const panelRun = data ? { ...run, ...data } : run;
  const hasData =
    panelRun.traceEvents.length > 0 || panelRun.trace.segments.length > 0;

  return (
    <MainPanelState
      title="Trace"
      loadingLabel="Loading run trace..."
      emptyLabel="Trace timeline and events will appear here when execution events are available."
      theme={theme}
      isLoading={isLoading}
      error={error}
      onRetry={onRetry}
      hasData={hasData}
    >
      <div className="space-y-3">
        <TraceSummarySection run={panelRun} theme={theme} />
        <article
          className="h-64 rounded-lg border"
          style={{
            borderColor: theme.panelBorder,
            backgroundColor: theme.surface,
          }}
        >
          <TraceTimeline run={panelRun} theme={theme} />
        </article>
        <article
          className="max-h-72 overflow-hidden rounded-lg border"
          style={{
            borderColor: theme.panelBorder,
            backgroundColor: theme.surface,
          }}
        >
          <TraceRawEvents run={panelRun} theme={theme} />
        </article>
      </div>
    </MainPanelState>
  );
}
