import { useMemo, useState } from "react";

import type { WorkspaceTheme } from "../theme";
import type { AgentWorkspaceRun, TraceTab } from "../types";
import { TraceConsoleHeader } from "./TraceConsoleHeader";
import { TraceGuardrailsView } from "./TraceGuardrailsView";
import { TraceRawEvents } from "./TraceRawEvents";
import { TraceRetriesView } from "./TraceRetriesView";
import { TraceTimeline } from "./TraceTimeline";

type TraceConsoleBarProps = {
  run: AgentWorkspaceRun;
  theme: WorkspaceTheme;
  activeTab?: TraceTab;
  defaultTab?: TraceTab;
  defaultCollapsed?: boolean;
  collapsed?: boolean;
  onTraceTabChange?: (tab: TraceTab) => void;
  onToggleCollapsed?: (collapsed: boolean) => void;
  rawEventsLoading?: boolean;
  rawEventsError?: Error | string | null;
  onRetryRawEvents?: () => void;
  guardrailsLoading?: boolean;
  guardrailsError?: Error | string | null;
  onRetryGuardrails?: () => void;
};

const FALLBACK_TABS: TraceTab[] = ["timeline", "raw", "guardrails", "retries"];

export function TraceConsoleBar({
  run,
  theme,
  activeTab: activeTabProp,
  defaultTab,
  defaultCollapsed = false,
  collapsed: collapsedProp,
  onTraceTabChange,
  onToggleCollapsed,
  rawEventsLoading = false,
  rawEventsError = null,
  onRetryRawEvents,
  guardrailsLoading = false,
  guardrailsError = null,
  onRetryGuardrails,
}: TraceConsoleBarProps) {
  const availableTabs = run.trace.tabs.length ? run.trace.tabs : FALLBACK_TABS;
  const initialTab = useMemo(() => {
    if (defaultTab && availableTabs.includes(defaultTab)) {
      return defaultTab;
    }
    if (availableTabs.includes(run.trace.activeTab)) {
      return run.trace.activeTab;
    }
    return availableTabs[0] ?? "timeline";
  }, [availableTabs, defaultTab, run.trace.activeTab]);

  // Fallback keeps uncontrolled behavior for standalone usage.
  const [internalActiveTab, setInternalActiveTab] =
    useState<TraceTab>(initialTab);
  const resolvedActiveTab = activeTabProp ?? internalActiveTab;
  const [internalCollapsed, setInternalCollapsed] = useState(defaultCollapsed);
  const collapsed = collapsedProp ?? internalCollapsed;

  const handleTabChange = (tab: TraceTab) => {
    if (activeTabProp === undefined) {
      setInternalActiveTab(tab);
    }
    onTraceTabChange?.(tab);
  };

  const handleToggleCollapsed = () => {
    const nextCollapsed = !collapsed;
    setInternalCollapsed(nextCollapsed);
    onToggleCollapsed?.(nextCollapsed);
  };

  return (
    <footer
      className="flex h-full min-h-0 min-w-0 flex-col overflow-hidden border-t"
      data-testid="trace-console-bar"
      style={{ borderColor: theme.panelBorder, backgroundColor: theme.panelBg }}
    >
      <TraceConsoleHeader
        activeTab={resolvedActiveTab}
        collapsed={collapsed}
        onTabChange={handleTabChange}
        onToggleCollapsed={handleToggleCollapsed}
        run={run}
        theme={theme}
      />
      {!collapsed ? (
        <div className="min-h-0 min-w-0 flex-1 overflow-auto">
          {resolvedActiveTab === "timeline" && (
            <TraceTimeline run={run} theme={theme} />
          )}
          {resolvedActiveTab === "raw" && (
            <TraceRawEvents
              run={run}
              theme={theme}
              isLoading={rawEventsLoading}
              error={rawEventsError}
              onRetry={onRetryRawEvents}
            />
          )}
          {resolvedActiveTab === "guardrails" && (
            <TraceGuardrailsView
              run={run}
              theme={theme}
              isLoading={guardrailsLoading}
              error={guardrailsError}
              onRetry={onRetryGuardrails}
            />
          )}
          {resolvedActiveTab === "retries" && (
            <TraceRetriesView run={run} theme={theme} />
          )}
        </div>
      ) : null}
    </footer>
  );
}
