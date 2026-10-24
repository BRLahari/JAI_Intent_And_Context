import type {
  RunStatus,
  TraceTab,
} from "@/features/agent-workspace/contracts/workspaceUiTypes";

export type {
  LocalShellSessionMarker,
  RunFilter,
  RunGroup,
  RunListItem,
  RunStatus,
  TraceTab,
  WorkspaceSessionGroup,
  WorkspaceSessionGroupLabel,
  WorkspaceSidebarSessionItem,
  WorkspaceTab,
} from "@/features/agent-workspace/contracts/workspaceUiTypes";

export type StepStatus = "DONE" | "ACTIVE" | "PENDING" | "BLOCKED";

export type ApprovalAction = "review" | "approve" | "deny";

export type RunStage = {
  id: string;
  label: string;
  status: StepStatus;
  taskLabel?: string | null;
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
  metadata?: Record<string, unknown>;
};

export type GuardrailEvent = {
  id: string;
  timestamp: string;
  checkId: string;
  status: "pass" | "warning" | "failed";
  message: string;
  metadata?: Record<string, unknown>;
};

export type EvidenceSource = {
  id: string;
  name: string;
  type:
    | "table"
    | "query"
    | "document"
    | "knowledge_base"
    | "file"
    | "api"
    | "policy"
    | "public_document"
    | "web"
    | "database"
    | "unknown";
  freshness: string;
  confidence: number;
  freshnessScore: number;
  metadata?: Record<string, unknown>;
};

export type TraceEvent = {
  id: string;
  timestamp: string;
  laneId: string;
  level: "info" | "warning" | "error";
  message: string;
  payload?: Record<string, unknown>;
};

export type MemoryLedgerItem = {
  id: string;
  // scope controls badge color and helps users understand persistence ownership.
  scope: "user" | "session" | "tenant" | "run";
  key: string;
  value: string;
  redactedValue?: string | null;
  reason: string;
  expiry: string;
  expiresAt?: string | null;
  rollbackAllowed?: boolean;
  traceEventId?: string | null;
  source?: string | null;
  metadata?: Record<string, unknown>;
};

export type NormalizedMemoryLedgerRow = Omit<
  MemoryLedgerItem,
  "scope" | "value"
> & {
  scope: MemoryLedgerItem["scope"] | "unknown";
  operation?: string;
  createdAt?: string;
  displayKey: string;
  displayValue: string;
  displayText: string;
  canRollback: boolean;
  /**
   * How many writes this row stands for. Repeated questions append a new ledger row
   * every time they are answered, so rows are grouped by key for display and this
   * records the size of the group.
   */
  writeCount?: number;
  /** True when a later row rolled this key back. */
  rolledBack?: boolean;
  /** Tokens avoided by reusing this answer, summed across the group's reuses. */
  tokensSaved?: number;
};

export type NormalizedMemorySafetySummaryItem = KeyValueItem;

// Normalized shape rendered by the Agent Workspace memory inspector section.
export type NormalizedMemory = {
  items: NormalizedMemoryLedgerRow[];
  safetySummary: NormalizedMemorySafetySummaryItem[];
};

export type InspectorConversationStatus = "complete" | "streaming" | "failed";

export type InspectorConversationRole = "user" | "assistant";

export type InspectorConversationMessage = {
  role: InspectorConversationRole;
  senderLabel: "You" | "Assistant";
  body: string[];
  timestamp?: string;
  status: InspectorConversationStatus;
  attachmentNames: string[];
};

export type NormalizedInspectorConversation = {
  messages: InspectorConversationMessage[];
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

export type TraceTimelineItem = {
  id: string;
  tone: "green" | "blue" | "amber";
  time: string;
  title: string;
  detail: string;
  /** Raw backend fields preserved so the plain-language activity view can classify events. */
  eventType?: string;
  actor?: string;
  status?: string;
  level?: string;
  sequence?: number;
};
export type KeyValueItem = {
  id: string;
  label: string;
  value: string;
  tone?: "default" | "success" | "warning";
};

export type NormalizedTraceTimelineItem = TraceTimelineItem;

export type NormalizedTraceHandoffRow = KeyValueItem;

export type NormalizedTraceRawEvent = TraceEvent;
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

// AgentWorkspacePage owns query state; inspector sections only render normalized props.
export type InspectorQuerySection<T> = {
  data?: T;
  isLoading: boolean;
  isFetching?: boolean;
  error?: Error | string | null;
  onRetry?: () => void;
};

export type InspectorSessionState = "none" | "local-shell" | "persisted-run";

// Normalized shape rendered by the Agent Workspace guardrails inspector section.
export type NormalizedGuardrails = {
  summary: GuardrailsState;
  checks: GuardrailCheck[];
  events: GuardrailEvent[];
};

export type NormalizedEvidenceSummaryCard = {
  id: string;
  label: string;
  value: string;
  tone?: "default" | "success" | "warning";
};

export type NormalizedEvidenceSourceRow = {
  id: string;
  name: string;
  nameRedacted?: boolean;
  sourceType?:
    | "table"
    | "query"
    | "document"
    | "knowledge_base"
    | "file"
    | "api"
    | "policy"
    | "public_document"
    | "web"
    | "database"
    | "unknown";
  typeLabel: string;
  freshnessLabel: string;
  freshnessStatus?: string;
  confidenceLabel: string;
  detail: string;
  confidence?: number;
  freshnessScore?: number;
  metadata?: Record<string, unknown>;
};

export type NormalizedEvidenceFreshnessItem = {
  id: string;
  label: string;
  valueLabel: string;
  valueHours?: number;
  freshnessScore?: number;
  freshnessStatus?: string;
  displayMode?: "bar" | "text";
};

// Normalized shape rendered by the Agent Workspace evidence inspector section.
export type NormalizedEvidence = {
  summaryCards: NormalizedEvidenceSummaryCard[];
  sourceRows: NormalizedEvidenceSourceRow[];
  confidenceLabel: string;
  confidence?: number;
  freshnessLabel: string;
  freshnessStatus?: string;
  freshnessItems: NormalizedEvidenceFreshnessItem[];
};

// Normalized shape rendered by the Agent Workspace trace inspector summary endpoint.
export type NormalizedTraceSummary = {
  timeline: NormalizedTraceTimelineItem[];
  handoffRows?: NormalizedTraceHandoffRow[];
  replayAvailable?: boolean;
};

// Normalized shape rendered by the Agent Workspace trace inspector detail endpoint.
export type NormalizedTraceDetail = {
  rawEvents: NormalizedTraceRawEvent[];
  warningEvents?: NormalizedTraceRawEvent[];
  retryGroups?: TraceRetryGroup[];
  lanes?: TraceLane[];
  segments?: TraceSegment[];
};

export type InspectorTraceSectionData = {
  summary?: NormalizedTraceSummary;
  detail?: NormalizedTraceDetail;
  trace?: AgentWorkspaceRun["trace"];
  traceEvents?: AgentWorkspaceRun["traceEvents"];
  retryGroups?: TraceRetryGroup[];
  latencySamples?: AgentWorkspaceRun["latencySamples"];
  metrics?: AgentWorkspaceRun["metrics"];
};

export type InspectorMemorySectionData = NormalizedMemory;

export type NormalizedOps = {
  evalMetrics: Array<{
    id: string;
    name: string;
    score: number;
    threshold: number;
    status: "pass" | "warning" | "failed";
  }>;
  signals: Array<{
    id: string;
    label: string;
    value: string;
    tone: "default" | "success" | "warning";
  }>;
  latencySamples: Array<{ timestamp: string; p50Ms: number; p95Ms: number }>;
  regressionWatch: {
    openCount: number;
    label: string;
    trendPoints: number[];
  } | null;
  summary: {
    retryCount: number;
    spikeCount: number;
    eventCount: number;
    budgetUsedLabel: string;
  };
  computedAt: string | null;
};

export type InspectorSectionMap = {
  overview: InspectorQuerySection<AgentWorkspaceRun>;
  guardrails: InspectorQuerySection<NormalizedGuardrails>;
  evidence: InspectorQuerySection<NormalizedEvidence>;
  trace: InspectorQuerySection<InspectorTraceSectionData>;
  traceSummary?: InspectorQuerySection<NormalizedTraceSummary>;
  traceDetail?: InspectorQuerySection<NormalizedTraceDetail>;
  conversation?: InspectorQuerySection<NormalizedInspectorConversation>;
  memory: InspectorQuerySection<NormalizedMemory>;
  ops: InspectorQuerySection<NormalizedOps>;
};
