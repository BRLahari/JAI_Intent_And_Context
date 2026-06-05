import type {
  EvidenceSummaryMetric,
  FreshnessMetric,
  GuardrailFeedItem,
  KeyValueItem,
  OpsSignal,
  TraceTimelineItem,
  WorkspaceTab,
} from "./types";

export const DEFAULT_SIDEBAR_WIDTH = 288;
export const MIN_SIDEBAR_WIDTH = 240;
export const MAX_SIDEBAR_WIDTH = 480;

export const DEFAULT_INSPECTOR_WIDTH = 360;
export const MIN_INSPECTOR_WIDTH = 300;
export const MAX_INSPECTOR_WIDTH = 560;

export const DEFAULT_TRACE_HEIGHT = 208;
export const COLLAPSED_TRACE_HEIGHT = 56;
export const MIN_TRACE_HEIGHT = 120;
export const MAX_TRACE_HEIGHT = 520;
export const MAX_TRACE_HEIGHT_RATIO = 0.55;

export const RESIZER_SIZE = 6;

export const STORAGE_KEYS = {
  sidebarWidth: "agentWorkspace.sidebarWidth",
  inspectorWidth: "agentWorkspace.inspectorWidth",
  traceHeight: "agentWorkspace.traceHeight",
};

export const WORKSPACE_TABS: WorkspaceTab[] = [
  "overview",
  "guardrails",
  "evidence",
  "trace",
  "memory",
  "ops",
];
export const INSPECTOR_VISIBLE_TABS: WorkspaceTab[] = WORKSPACE_TABS;

export const WORKSPACE_TAB_LABELS: Record<WorkspaceTab, string> = {
  overview: "Overview",
  guardrails: "Guardrails",
  evidence: "Evidence",
  trace: "Trace",
  memory: "Memory",
  ops: "Ops",
};

export const GUARDRAIL_EVENT_FEED: GuardrailFeedItem[] = [
  { id: "gf-1", timestamp: "14:22:09", message: "dlp.scan output → ok" },
  {
    id: "gf-2",
    timestamp: "14:22:08",
    message: "schema.chart_spec → missing `unit`",
  },
  {
    id: "gf-3",
    timestamp: "14:22:07",
    message: "policy.warehouse_scope → finance_curated",
  },
  { id: "gf-4", timestamp: "14:22:05", message: "injection.scan → 0 matches" },
  { id: "gf-5", timestamp: "14:22:03", message: "run.start by priya@acme" },
];

export const EVIDENCE_SUMMARY_METRICS: EvidenceSummaryMetric[] = [
  { id: "es-1", label: "Sources", value: "4" },
  { id: "es-2", label: "Retrieved docs", value: "7" },
  { id: "es-3", label: "Memory items", value: "2" },
  { id: "es-4", label: "Tool outputs", value: "3" },
];

export const EVIDENCE_FRESHNESS: FreshnessMetric[] = [
  { id: "fr-1", label: "revenue_lines", valueLabel: "0.1h", valueHours: 0.1 },
  { id: "fr-2", label: "test_accounts", valueLabel: "1h", valueHours: 1 },
  { id: "fr-3", label: "qoq_threshold", valueLabel: "312.0h", valueHours: 312 },
];

export const TRACE_TIMELINE_ITEMS: TraceTimelineItem[] = [
  {
    id: "tt-1",
    tone: "blue",
    time: "14:21.420",
    title: "respond.compose",
    detail: "chart_agent merged",
  },
  {
    id: "tt-2",
    tone: "amber",
    time: "14:20.912",
    title: "validate.schema",
    detail: "chart_spec missing unit",
  },
  {
    id: "tt-3",
    tone: "blue",
    time: "14:20.810",
    title: "handoff",
    detail: "finance_sql_agent → chart_agent",
  },
  {
    id: "tt-4",
    tone: "green",
    time: "14:20.642",
    title: "tool.run_sql.complete",
    detail: "1284 rows · 412ms",
  },
  {
    id: "tt-5",
    tone: "green",
    time: "14:20.001",
    title: "policy_check",
    detail: "scope=finance_curated",
  },
  {
    id: "tt-6",
    tone: "green",
    time: "14:20.320",
    title: "plan.compile",
    detail: "4 steps · est $0.018",
  },
  {
    id: "tt-7",
    tone: "blue",
    time: "14:21.094",
    title: "run.start",
    detail: "by priya@acme",
  },
];

export const TRACE_HANDOFF_ITEMS: KeyValueItem[] = [
  { id: "hv-1", label: "From", value: "finance_sql_agent" },
  { id: "hv-2", label: "To", value: "chart_agent" },
  { id: "hv-3", label: "Contract", value: "ChartSpecV1" },
  { id: "hv-4", label: "Verified", value: "✓ payload valid", tone: "success" },
];

export const MEMORY_SAFETY_ITEMS: KeyValueItem[] = [
  { id: "ms-1", label: "Writes this run", value: "2" },
  { id: "ms-2", label: "Sensitive PII", value: "none stored", tone: "success" },
  { id: "ms-3", label: "Rollback window", value: "7 days" },
];

export const OPS_SIGNALS: OpsSignal[] = [
  { id: "op-1", label: "Tool retries", value: "0" },
  { id: "op-2", label: "Loop detector", value: "quiet", tone: "success" },
  {
    id: "op-3",
    label: "Cost trajectory",
    value: "+0.01% vs avg",
    tone: "success",
  },
  {
    id: "op-4",
    label: "Latency spike (5m)",
    value: "1 outlier (812ms)",
    tone: "warning",
  },
];
