import type { KeyValueItem, OpsSignal, WorkspaceTab } from "./types";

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
