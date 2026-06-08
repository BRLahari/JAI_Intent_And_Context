import { useMemo } from "react";

import { DEFAULT_INSPECTOR_WIDTH, WORKSPACE_TAB_LABELS } from "../constants";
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
  InspectorSectionEmpty,
  InspectorSectionError,
  InspectorSectionSkeleton,
} from "./InspectorSectionState";
import { InspectorTabs } from "./InspectorTabs";
import { MemorySection } from "./MemorySection";
import { OpsSection } from "./OpsSection";
import { ToolChoiceCard } from "./ToolChoiceCard";
import { TraceSummarySection } from "./TraceSummarySection";
import { UncertaintySection } from "./UncertaintySection";

type RunInspectorActions = {
  approval?: {
    onReview?: (approvalId: string) => void;
    onApprove?: (approvalId: string) => void;
    onDeny?: (approvalId: string) => void;
  };
  memory?: {
    onRollback?: (itemId: string) => void;
    onExport?: () => void;
  };
  export?: {
    onExportRun?: (format: "json" | "markdown") => void;
  };
};

type RunInspectorActionState = {
  approval?: Partial<Record<ApprovalAction, boolean>>;
  memory?: {
    isRollingBack?: boolean;
    isExporting?: boolean;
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

function mergeSectionRun(
  run: AgentWorkspaceRun,
  activeTab: Exclude<WorkspaceTab, "overview">,
  sections: InspectorSectionMap,
): AgentWorkspaceRun {
  if (activeTab === "evidence") {
    const data = sections.evidence.data;
    return {
      ...run,
      evidence: data?.evidence ?? run.evidence,
      evidenceSources: data?.evidenceSources ?? run.evidenceSources,
    };
  }

  if (activeTab === "trace") {
    const data = sections.trace.data;
    return {
      ...run,
      trace: data?.trace
        ? {
            ...data.trace,
            retryGroups: data.retryGroups ?? data.trace.retryGroups,
          }
        : run.trace,
      traceEvents: data?.traceEvents ?? run.traceEvents,
      latencySamples: data?.latencySamples ?? run.latencySamples,
      metrics: data?.metrics ?? run.metrics,
    };
  }

  if (activeTab === "memory") {
    const data = sections.memory.data;
    return {
      ...run,
      memoryLedger: data?.memoryLedger ?? run.memoryLedger,
    };
  }

  const data = sections.ops.data;
  return {
    ...run,
    opsEvalMetrics: data?.opsEvalMetrics ?? run.opsEvalMetrics,
    latencySamples: data?.latencySamples ?? run.latencySamples,
    metrics: data?.metrics ?? run.metrics,
  };
}

export function RunInspectorPanel({
  run,
  theme,
  activeTab,
  onTabChange,
  width,
  sessionState,
  sections,
  tabDots,
}: RunInspectorPanelProps) {
  const content = useMemo(() => {
    if (sessionState === "none") {
      return <InspectorNoSessionState theme={theme} />;
    }

    if (!run) {
      return <InspectorNoSessionState theme={theme} />;
    }

    if (activeTab === "overview") {
      return (
        <>
          <CurrentRunSection run={run} theme={theme} />
          <BlockedSection run={run} theme={theme} />
          <UncertaintySection run={run} theme={theme} />
          <ToolChoiceCard toolChoices={run.toolChoices} theme={theme} compact />
        </>
      );
    }

    const section = sections[activeTab];

    if (activeTab === "guardrails") {
      return (
        <GuardrailsSection
          section={
            sessionState === "local-shell"
              ? {
                  ...sections.guardrails,
                  data: undefined,
                  isLoading: false,
                  error: null,
                }
              : sections.guardrails
          }
          theme={theme}
          fallbackRun={sessionState === "local-shell" ? undefined : run}
        />
      );
    }

    if (sessionState === "local-shell") {
      return <InspectorLocalShellState theme={theme} />;
    }
    const label = WORKSPACE_TAB_LABELS[activeTab];

    if (section.isLoading) {
      return <InspectorSectionSkeleton title={label} theme={theme} />;
    }

    if (section.error) {
      return (
        <InspectorSectionError
          title={label}
          error={section.error}
          onRetry={section.onRetry}
          theme={theme}
        />
      );
    }

    if (!section.data) {
      return <InspectorSectionEmpty title={label} theme={theme} />;
    }

    const sectionRun = mergeSectionRun(run, activeTab, sections);

    if (activeTab === "evidence") {
      return <EvidenceSection run={sectionRun} theme={theme} />;
    }
    if (activeTab === "trace") {
      return <TraceSummarySection run={sectionRun} theme={theme} />;
    }
    if (activeTab === "memory") {
      return <MemorySection run={sectionRun} theme={theme} />;
    }
    return <OpsSection run={sectionRun} theme={theme} />;
  }, [activeTab, run, sections, sessionState, theme]);

  return (
    <aside
      className="h-full shrink-0 overflow-hidden border-l"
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
      <div className="h-[calc(100%-39px)] min-h-0 space-y-3 overflow-y-auto p-4 text-sm">
        {content}
      </div>
    </aside>
  );
}
