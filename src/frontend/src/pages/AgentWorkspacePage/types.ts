import type {
  WorkspaceEvidenceSourceItem,
  WorkspaceGuardrailCheckRead,
  WorkspaceGuardrailEventRead,
  WorkspaceMemoryLedgerRow,
  WorkspaceOpsEvalMetric,
  WorkspaceOpsSignal,
  WorkspaceRegressionWatch,
} from "@/controllers/API/queries/workspace";

export type RunStatus =
  | "RUNNING"
  | "PENDING"
  | "COMPLETED"
  | "FAILED"
  | "BLOCKED";

export type RunFilter = "all" | "active" | "pending" | "failed";

export type RunListItem = {
  id: string;
  title: string;
  agentName: string;
  status: RunStatus;
  timeLabel: string;
};

export type WorkspaceSessionGroupLabel = "PINNED" | "TODAY" | "EARLIER";

export type WorkspaceSidebarSessionItem = {
  id: string;
  title: string;
  agentName: string;
  timeLabel: string;
  status: RunStatus;
  runId?: string;
  isLocalShell?: boolean;
  isDefault?: boolean;
};

export type WorkspaceSessionGroup = {
  label: WorkspaceSessionGroupLabel;
  sessions: WorkspaceSidebarSessionItem[];
};

export type RunGroup = {
  label: WorkspaceSessionGroupLabel;
  runs: RunListItem[];
};

export type StepStatus = "DONE" | "ACTIVE" | "PENDING" | "BLOCKED";

export type WorkspaceTab =
  | "overview"
  | "guardrails"
  | "evidence"
  | "trace"
  | "memory"
  | "ops";

export type TraceTab = "timeline" | "raw" | "guardrails" | "retries";

export type ApprovalAction = "review" | "approve" | "deny";

export type RunStage = {
  id: string;
  label: string;
  status: StepStatus;
};

export type RunPlanStep = {
  id: string;
  index: number;
  label: string;
  status: StepStatus;
};

export type WorkspaceEvent = {
  id: string;
  timestamp: string;
  actor: "user" | "assistant" | "tool";
  summary: string;
};

export type ToolChoice = {
  id: string;
  name: string;
  reason: string;
  score: number;
  selected?: boolean;
};

export type RunMetrics = {
  p95Ms: number;
  tokenCount: number;
  costUsd: number;
  eventCount: number;
  retryCount: number;
  spikeCount: number;
  budgetUsedLabel: string;
};

export type ApprovalState = {
  id: string;
  pendingCount: number;
  title: string;
  description: string;
  recommendedAction: ApprovalAction;
};

export type UncertaintyState = {
  level: "low" | "medium" | "high";
  confidence: number;
  reasons: string[];
};

export type EvidenceState = {
  warehouse: string;
  source: string;
  freshness: string;
  rowsScanned: string;
  queryHash: string;
};

export type GuardrailsState = {
  passed: number;
  total: number;
  status: "pass" | "warning" | "failed";
};

export type TraceSegment = {
  id: string;
  left: number;
  top: number;
  width: number;
  height: number;
  tone: "green" | "blue" | "orange" | "red";
};

export type TraceLane = {
  id: string;
  label: string;
};

export type TraceRetryGroup = {
  id: string;
  label: string;
  reason?: string;
  count: number;
  eventCount?: number;
};

export type TraceState = {
  activeTab: TraceTab;
  tabs: TraceTab[];
  axisLabels: string[];
  lanes: TraceLane[];
  segments: TraceSegment[];
  retryGroups?: TraceRetryGroup[];
};

export type GuardrailCheck = {
  id: string;
  name: string;
  status: "pass" | "warn" | "warning" | "failed";
  detail: string;
};

export type GuardrailEvent = {
  id: string;
  timestamp: string;
  checkId: string;
  status: "pass" | "warning" | "failed";
  message: string;
};

export type EvidenceSource = {
  id: string;
  name: string;
  type: "table" | "query" | "document" | "api";
  freshness: string;
  confidence: number;
  freshnessScore: number;
};

export type TraceEvent = {
  id: string;
  timestamp: string;
  laneId: string;
  level: "info" | "warning" | "error";
  message: string;
};

export type MemoryLedgerItem = {
  id: string;
  // scope controls badge color and helps users understand persistence ownership.
  scope: "user" | "session" | "tenant";
  key: string;
  value: string;
  redactedValue?: string | null;
  reason: string;
  expiry: string;
  expiresAt?: string | null;
  rollbackAllowed?: boolean;
  traceEventId?: string | null;
};

export type OpsEvalMetric = {
  id: string;
  name: string;
  score: number;
  threshold: number;
  status: "pass" | "warning" | "failed";
};

export type LatencySample = {
  timestamp: string;
  p50Ms: number;
  p95Ms: number;
};

export type GuardrailFeedItem = {
  id: string;
  timestamp: string;
  message: string;
};
export type EvidenceSummaryMetric = {
  id: string;
  label: string;
  value: string;
};
export type FreshnessMetric = {
  id: string;
  label: string;
  valueLabel: string;
  valueHours: number;
};
export type TraceTimelineItem = {
  id: string;
  tone: "green" | "blue" | "amber";
  time: string;
  title: string;
  detail: string;
};
export type KeyValueItem = {
  id: string;
  label: string;
  value: string;
  tone?: "default" | "success" | "warning";
};
export type OpsSignal = {
  id: string;
  label: string;
  value: string;
  tone?: "default" | "success" | "warning";
};

export type RunDisplayInfo = {
  environmentChipText?: string;
  scopeChipText?: string;
  scopeLocked?: boolean;
  pinned?: boolean;
  tenantChipText?: string;
  topBarTitle?: string;
  statusText?: RunStatus;
  progressLetters?: string[];
  metricsText?: {
    step?: string;
    elapsed?: string;
    events?: string;
    p95?: string;
    tokens?: string;
    cost?: string;
  };
  approvalsText?: string;
  notificationAttentionCount?: number;
  /** @deprecated Backward-compatible API field; value is an attention count, not unread state. */
  unreadNotificationsCount?: number;
  runHeaderChipValues?: {
    runId?: string;
    path?: string;
  };
};

export type AgentWorkspaceRun = {
  id: string;
  title: string;
  runDisplayId: string;
  agentName: string;
  agentPath: string;
  environment: string;
  scope: string;
  tenant: string;
  display?: RunDisplayInfo;
  startedAt: string;
  updatedAt?: string;
  initiatedBy: string;
  status: RunStatus;
  currentStep: number;
  totalSteps: number;
  stages: RunStage[];
  plan: RunPlanStep[];
  toolChoices: ToolChoice[];
  metrics: RunMetrics;
  approval: ApprovalState;
  uncertainty: UncertaintyState;
  evidence: EvidenceState;
  guardrails: GuardrailsState;
  trace: TraceState;
  events: WorkspaceEvent[];
  guardrailChecks: GuardrailCheck[];
  guardrailEvents: GuardrailEvent[];
  evidenceSources: EvidenceSource[];
  traceEvents: TraceEvent[];
  memoryLedger: MemoryLedgerItem[];
  opsEvalMetrics: OpsEvalMetric[];
  latencySamples: LatencySample[];
};
/**
 * Parent-owned query section consumed by RunInspectorPanel.
 * RunInspectorPanel must not own React Query hooks for inspector data.
 */
export type InspectorQuerySection<T> = {
  data?: T;
  loading: boolean;
  error?: Error | null;
  retry: () => void;
};

export type QuerySection<T> = InspectorQuerySection<T>;

export type GuardrailsInspectorData = Partial<
  Pick<AgentWorkspaceRun, "guardrails">
> & {
  summary?: string;
  checks?: Array<GuardrailCheck | WorkspaceGuardrailCheckRead>;
  events?: Array<GuardrailEvent | WorkspaceGuardrailEventRead>;
  guardrailChecks?: Array<GuardrailCheck | WorkspaceGuardrailCheckRead>;
  guardrailEvents?: Array<GuardrailEvent | WorkspaceGuardrailEventRead>;
};

export type EvidenceInspectorData = Partial<
  Pick<AgentWorkspaceRun, "evidence">
> & {
  summary?: string;
  sources?: Array<EvidenceSource | WorkspaceEvidenceSourceItem>;
  evidenceSources?: Array<EvidenceSource | WorkspaceEvidenceSourceItem>;
  confidence?: number | string | null;
  freshness?: string | null;
};

export type TraceInspectorData = Partial<
  Pick<
    AgentWorkspaceRun,
    "trace" | "traceEvents" | "latencySamples" | "metrics"
  >
> & {
  summary?: string;
  summaryTimeline?: TraceTimelineItem[];
  rawEventCount?: number;
  retryGroups?: AgentWorkspaceRun["trace"]["retryGroups"];
};

export type MemoryInspectorData = {
  ledgerRows?: MemoryLedgerItem[];
  memoryLedger?: MemoryLedgerItem[];
  items?: Array<MemoryLedgerItem | WorkspaceMemoryLedgerRow>;
};

export type OpsInspectorData = Partial<
  Pick<AgentWorkspaceRun, "metrics" | "latencySamples">
> & {
  opsEvalMetrics?: Array<OpsEvalMetric | WorkspaceOpsEvalMetric>;
  evalMetrics?: Array<OpsEvalMetric | WorkspaceOpsEvalMetric>;
  signals?: Array<OpsSignal | WorkspaceOpsSignal>;
  opsSignals?: Array<OpsSignal | WorkspaceOpsSignal>;
  regressionWatch?: WorkspaceRegressionWatch;
};

/**
 * Parent-owned inspector query sections for RunInspectorPanel.
 * Keep these hooks in the parent and pass results down instead of creating
 * React Query ownership inside the inspector panel.
 */
export type RunInspectorPanelData = {
  guardrails: InspectorQuerySection<GuardrailsInspectorData>;
  evidence: InspectorQuerySection<EvidenceInspectorData>;
  trace: InspectorQuerySection<TraceInspectorData>;
  memory: InspectorQuerySection<MemoryInspectorData>;
  ops: InspectorQuerySection<OpsInspectorData>;
};
