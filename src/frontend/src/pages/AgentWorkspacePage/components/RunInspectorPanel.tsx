import { useMemo } from "react";

import { DEFAULT_INSPECTOR_WIDTH } from "../constants";
import type { WorkspaceTheme } from "../theme";
import type {
  AgentWorkspaceRun,
  EvidenceSource,
  GuardrailCheck,
  GuardrailEvent,
  MemoryLedgerItem,
  OpsEvalMetric,
  RunInspectorPanelData,
  WorkspaceTab,
} from "../types";
import { BlockedSection } from "./BlockedSection";
import { CurrentRunSection } from "./CurrentRunSection";
import { EvidenceSection } from "./EvidenceSection";
import { GuardrailsSection } from "./GuardrailsSection";
import { InspectorTabs } from "./InspectorTabs";
import { MemorySection } from "./MemorySection";
import { OpsSection } from "./OpsSection";
import { ToolChoiceCard } from "./ToolChoiceCard";
import { TraceSummarySection } from "./TraceSummarySection";
import { UncertaintySection } from "./UncertaintySection";

type InspectorGuardrailCheck = NonNullable<
  NonNullable<RunInspectorPanelData["guardrails"]["data"]>["guardrailChecks"]
>[number];

type InspectorGuardrailEvent = NonNullable<
  NonNullable<RunInspectorPanelData["guardrails"]["data"]>["guardrailEvents"]
>[number];

type InspectorEvidenceSource = NonNullable<
  NonNullable<RunInspectorPanelData["evidence"]["data"]>["evidenceSources"]
>[number];

type InspectorMemoryItem = NonNullable<
  NonNullable<RunInspectorPanelData["memory"]["data"]>["items"]
>[number];

type InspectorOpsEvalMetric = NonNullable<
  NonNullable<RunInspectorPanelData["ops"]["data"]>["opsEvalMetrics"]
>[number];

type RunInspectorPanelProps = {
  run: AgentWorkspaceRun;
  theme: WorkspaceTheme;
  activeTab?: WorkspaceTab;
  onTabChange?: (tab: WorkspaceTab) => void;
  onReviewApproval?: (approvalId: string) => void;
  width?: number;
  /**
   * Parent-owned query sections consumed by this panel.
   * RunInspectorPanel must not create or own React Query hooks.
   */
  inspectorData?: RunInspectorPanelData;
  /** Indicates that query-backed inspector data can be used for a saved run. */
  hasPersistedRun?: boolean;
  /** Persisted run identifier for parent-owned inspector query sections. */
  runId?: string;
};

function normalizeGuardrailCheck(
  check: InspectorGuardrailCheck,
  index: number,
): GuardrailCheck {
  const status =
    check.status === "warn" ||
    check.status === "warning" ||
    check.status === "failed"
      ? check.status
      : "pass";

  return {
    id: check.id || `guardrail-check-${index}`,
    name: check.name || "Guardrail check",
    status,
    detail: check.detail ?? "—",
  };
}

function normalizeGuardrailEvent(
  event: InspectorGuardrailEvent,
  index: number,
): GuardrailEvent {
  const status =
    event.status === "warning" || event.status === "failed"
      ? event.status
      : "pass";

  return {
    id: event.id || `guardrail-event-${index}`,
    timestamp:
      "timestamp" in event && event.timestamp
        ? event.timestamp
        : "createdAt" in event && event.createdAt
          ? event.createdAt
          : "—",
    checkId: event.checkId ?? "—",
    status,
    message: event.message || "Guardrail event",
  };
}

function normalizeEvidenceSource(
  source: InspectorEvidenceSource,
  index: number,
): EvidenceSource {
  if ("type" in source) {
    return source;
  }

  const sourceType = source.sourceType;
  const type =
    sourceType === "table" ||
    sourceType === "query" ||
    sourceType === "document" ||
    sourceType === "api"
      ? sourceType
      : "document";

  return {
    id: source.id || `evidence-source-${index}`,
    name: source.name ?? "Evidence source",
    type,
    freshness: source.freshness ?? "—",
    confidence: source.confidence ?? 0,
    freshnessScore: 0,
  };
}

function normalizeMemoryItem(
  item: InspectorMemoryItem,
  index: number,
): MemoryLedgerItem {
  const scope =
    item.scope === "session" || item.scope === "tenant" ? item.scope : "user";

  return {
    id: item.id || `memory-${index}`,
    scope,
    key: item.key,
    value: item.value ?? "—",
    redactedValue: item.redactedValue,
    reason: item.reason ?? "—",
    expiry: item.expiry ?? item.expiresAt ?? "—",
    expiresAt: item.expiresAt,
    rollbackAllowed: item.rollbackAllowed,
    traceEventId: item.traceEventId,
  };
}

function normalizeOpsEvalMetric(
  metric: InspectorOpsEvalMetric,
  index: number,
): OpsEvalMetric {
  const status =
    metric.status === "warning" || metric.status === "failed"
      ? metric.status
      : "pass";

  return {
    id: metric.id || `ops-${index}`,
    name: metric.name || "metric",
    score: metric.score,
    threshold: metric.threshold,
    status,
  };
}

function applyInspectorData(
  run: AgentWorkspaceRun,
  inspectorData?: RunInspectorPanelData,
): AgentWorkspaceRun {
  if (!inspectorData) {
    return run;
  }

  const guardrailsData = inspectorData.guardrails.data;
  const evidenceData = inspectorData.evidence.data;
  const traceData = inspectorData.trace.data;
  const memoryData = inspectorData.memory.data;
  const opsData = inspectorData.ops.data;

  return {
    ...run,
    guardrails: guardrailsData?.guardrails ?? run.guardrails,
    guardrailChecks: (
      guardrailsData?.checks ??
      guardrailsData?.guardrailChecks ??
      run.guardrailChecks
    ).map(normalizeGuardrailCheck),
    guardrailEvents: (
      guardrailsData?.events ??
      guardrailsData?.guardrailEvents ??
      run.guardrailEvents
    ).map(normalizeGuardrailEvent),
    evidence: evidenceData?.evidence ?? run.evidence,
    evidenceSources: (
      evidenceData?.sources ??
      evidenceData?.evidenceSources ??
      run.evidenceSources
    ).map(normalizeEvidenceSource),
    trace: traceData?.trace
      ? {
          ...traceData.trace,
          retryGroups:
            traceData.retryGroups ??
            traceData.trace.retryGroups ??
            run.trace.retryGroups,
        }
      : traceData?.retryGroups
        ? {
            ...run.trace,
            retryGroups: traceData.retryGroups,
          }
        : run.trace,
    traceEvents: traceData?.traceEvents ?? run.traceEvents,
    memoryLedger: (
      memoryData?.ledgerRows ??
      memoryData?.items ??
      memoryData?.memoryLedger ??
      run.memoryLedger
    ).map(normalizeMemoryItem),
    metrics: opsData?.metrics ?? traceData?.metrics ?? run.metrics,
    opsEvalMetrics: (
      opsData?.opsEvalMetrics ??
      opsData?.evalMetrics ??
      run.opsEvalMetrics
    ).map(normalizeOpsEvalMetric),
    latencySamples:
      opsData?.latencySamples ??
      traceData?.latencySamples ??
      run.latencySamples,
  };
}

export function RunInspectorPanel({
  run,
  theme,
  activeTab = "overview",
  onTabChange = () => {},
  width,
  inspectorData,
}: RunInspectorPanelProps) {
  const inspectorRun = useMemo(
    () => applyInspectorData(run, inspectorData),
    [run, inspectorData],
  );

  const content = useMemo(() => {
    if (activeTab === "guardrails")
      return <GuardrailsSection run={inspectorRun} theme={theme} />;
    if (activeTab === "evidence")
      return <EvidenceSection run={inspectorRun} theme={theme} />;
    if (activeTab === "trace")
      return <TraceSummarySection run={inspectorRun} theme={theme} />;
    if (activeTab === "memory")
      return <MemorySection run={inspectorRun} theme={theme} />;
    if (activeTab === "ops")
      return <OpsSection run={inspectorRun} theme={theme} />;
    return (
      <>
        <CurrentRunSection run={inspectorRun} theme={theme} />
        <BlockedSection run={inspectorRun} theme={theme} />
        <UncertaintySection run={inspectorRun} theme={theme} />
        <ToolChoiceCard
          toolChoices={inspectorRun.toolChoices}
          theme={theme}
          compact
        />
      </>
    );
  }, [activeTab, inspectorRun, theme]);

  const tabDots = useMemo(
    () => ({
      guardrails: inspectorRun.guardrailChecks.some(
        (check) => check.status === "warning" || check.status === "failed",
      ),
    }),
    [inspectorRun.guardrailChecks],
  );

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
