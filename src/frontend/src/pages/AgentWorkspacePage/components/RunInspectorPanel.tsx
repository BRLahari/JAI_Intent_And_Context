import { useMemo } from "react";

import { DEFAULT_INSPECTOR_WIDTH } from "../constants";
import type { WorkspaceTheme } from "../theme";
import type {
  AgentWorkspaceRun,
  ApprovalAction,
  InspectorSectionMap,
  InspectorSessionState,
  WorkspaceTab,
} from "../types";
import { BlockedSection } from "./BlockedSection";
import { CurrentRunSection } from "./CurrentRunSection";
import { EvidenceSection } from "./EvidenceSection";
import { GuardrailsSection } from "./GuardrailsSection";
import {
  InspectorLocalShellState,
  InspectorNoSessionState,
  InspectorSectionError,
  InspectorSectionSkeleton,
} from "./InspectorSectionState";
import {
  getInspectorPanelId,
  getInspectorTabId,
  InspectorTabs,
} from "./InspectorTabs";
import { MemorySection } from "./MemorySection";
import { OpsSection } from "./OpsSection";
import { ToolChoiceCard } from "./ToolChoiceCard";
import { TraceSummarySection } from "./TraceSummarySection";
import { UncertaintySection } from "./UncertaintySection";

type RunInspectorActions = {
  approval?: {
    onResolve?: (approvalId: string, action: ApprovalAction) => void;
  };
  memory?: {
    onRollback?: (itemId: string, reason: string) => void;
    onExport?: () => void;
  };
  export?: {
    onExportRun?: (format: "json" | "markdown") => void;
  };
};

type RunInspectorActionState = {
  approval?: Partial<Record<ApprovalAction, boolean>> & {
    error?: Error | string | null;
  };
  memory?: {
    isRollingBack?: boolean;
    rollingBackMemoryEntryId?: string | null;
    isExporting?: boolean;
    error?: Error | string | null;
  };
  export?: {
    isExportingJson?: boolean;
    isExportingMarkdown?: boolean;
  };
};

type RunInspectorPanelProps = {
  run?: AgentWorkspaceRun;
  sessionState: InspectorSessionState;
  sections: InspectorSectionMap;
  tabDots: Partial<Record<WorkspaceTab, boolean>>;
  theme: WorkspaceTheme;
  activeTab: WorkspaceTab;
  onTabChange: (tab: WorkspaceTab) => void;
  width?: number;
  actions?: RunInspectorActions;
  actionState?: RunInspectorActionState;
};

export function RunInspectorPanel({
  run,
  theme,
  activeTab,
  onTabChange,
  width,
  sessionState,
  sections,
  tabDots,
  actions,
  actionState,
}: RunInspectorPanelProps) {
  const content = useMemo(() => {
    if (sessionState === "none") {
      return <InspectorNoSessionState theme={theme} />;
    }

    if (activeTab === "overview") {
      if (sessionState === "local-shell") {
        return <InspectorLocalShellState theme={theme} />;
      }

      if (sections.overview.isLoading) {
        return <InspectorSectionSkeleton title="Overview" theme={theme} />;
      }

      if (sections.overview.error) {
        return (
          <InspectorSectionError
            title="Overview"
            error={sections.overview.error}
            onRetry={sections.overview.onRetry}
            theme={theme}
          />
        );
      }

      if (!run) {
        return <InspectorNoSessionState theme={theme} />;
      }

      return (
        <>
          <CurrentRunSection run={run} theme={theme} />
          {run.stages.length > 0 && (
            <section
              className="rounded-md border p-4"
              aria-label="Run tasks"
              style={{
                borderColor: theme.panelBorder,
                backgroundColor: theme.surface,
              }}
            >
              <h3
                className="mb-3 text-[11px] font-semibold uppercase"
                style={{ color: theme.textSecondary }}
              >
                Tasks
              </h3>
              <ol className="space-y-3">
                {run.stages.map((task) => (
                  <li key={task.id} className="flex items-start gap-2 text-xs">
                    <span
                      style={{
                        color:
                          task.status === "DONE"
                            ? theme.success
                            : task.status === "BLOCKED"
                              ? theme.error
                              : task.status === "ACTIVE"
                                ? theme.warning
                                : theme.textMuted,
                      }}
                      aria-hidden="true"
                    >
                      {task.status === "DONE"
                        ? "✓"
                        : task.status === "ACTIVE"
                          ? "◉"
                          : task.status === "BLOCKED"
                            ? "!"
                            : "○"}
                    </span>
                    <span
                      className="min-w-0 flex-1"
                      style={{ color: theme.textPrimary }}
                    >
                      {task.taskLabel || task.label}
                      <span
                        className="block text-[10px]"
                        style={{ color: theme.textTertiary }}
                      >
                        {task.label} · {task.status.toLowerCase()}
                      </span>
                    </span>
                  </li>
                ))}
              </ol>
            </section>
          )}
          <BlockedSection
            run={run}
            theme={theme}
            onResolveApproval={actions?.approval?.onResolve}
            actionState={actionState?.approval}
            actionError={actionState?.approval?.error}
          />
          <UncertaintySection run={run} theme={theme} />
          <ToolChoiceCard toolChoices={run.toolChoices} theme={theme} compact />
        </>
      );
    }

    if (
      sessionState === "local-shell" &&
      activeTab !== "memory" &&
      activeTab !== "ops"
    ) {
      return <InspectorLocalShellState theme={theme} />;
    }

    if (!run) {
      return <InspectorNoSessionState theme={theme} />;
    }

    if (activeTab === "memory") {
      // Ledger only. The conversation transcript that used to render here read the
      // exact same query as the centre panel, so it was a narrower copy of what the
      // user was already looking at, and it pushed the ledger out of view. What the
      // agent remembered, why it was reused, and how to drop it is the one thing
      // this tab shows that is not visible anywhere else.
      return (
        <MemorySection
          section={sections.memory}
          theme={theme}
          actionState={actionState?.memory}
          onRollbackMemoryRow={actions?.memory?.onRollback}
          onExportMemoryLedger={actions?.memory?.onExport}
          sessionState={sessionState}
        />
      );
    }

    if (activeTab === "ops") {
      return (
        <OpsSection
          section={sections.ops}
          theme={theme}
          sessionState={sessionState}
        />
      );
    }

    if (activeTab === "guardrails") {
      return (
        <GuardrailsSection
          section={sections.guardrails}
          theme={theme}
          fallbackRun={run}
        />
      );
    }

    if (activeTab === "evidence") {
      return (
        <EvidenceSection
          section={sections.evidence}
          theme={theme}
          fallbackRun={run}
        />
      );
    }

    if (activeTab === "trace") {
      return (
        <TraceSummarySection
          summarySection={
            sections.traceSummary ?? {
              data: { timeline: [], handoffRows: [] },
              isLoading: false,
            }
          }
          detailSection={
            sections.traceDetail ?? {
              data: { rawEvents: [], retryGroups: [] },
              isLoading: false,
            }
          }
          theme={theme}
        />
      );
    }

    return null;
  }, [actions, actionState, activeTab, run, sections, sessionState, theme]);

  return (
    <aside
      className="h-full min-h-0 min-w-0 shrink-0 overflow-hidden border-l"
      style={{
        borderColor: theme.panelBorder,
        backgroundColor: theme.panelBg,
        width: width ?? DEFAULT_INSPECTOR_WIDTH,
      }}
    >
      <InspectorTabs
        activeTab={activeTab}
        onTabChange={onTabChange}
        theme={theme}
        tabDots={tabDots}
      />
      <div
        aria-labelledby={getInspectorTabId(activeTab)}
        className="h-[calc(100%-39px)] min-h-0 space-y-3 overflow-y-auto p-4 text-sm"
        id={getInspectorPanelId(activeTab)}
        role="tabpanel"
      >
        {content}
      </div>
    </aside>
  );
}
