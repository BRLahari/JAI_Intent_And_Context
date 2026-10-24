import type { UseQueryResult } from "@tanstack/react-query";
import type { useQueryFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";
import type { WorkspaceEvidenceSourceItem } from "./use-get-run-evidence";
import type {
  WorkspaceGuardrailCheckRead,
  WorkspaceGuardrailEventRead,
} from "./use-get-run-guardrails";
import type { WorkspaceMemoryLedgerRow } from "./use-get-run-memory";
import type {
  WorkspaceLatencySample,
  WorkspaceOpsEvalMetric,
} from "./use-get-run-ops";
import type { WorkspaceTraceRawEvent } from "./use-get-run-trace";
import type { WorkspaceRunStatus } from "./use-post-create-run";
import {
  retryOnTransientNetworkError,
  transientNetworkRetryDelay,
} from "@/features/agent-workspace/utils/requestErrors";

export type WorkspaceStageStatus = "DONE" | "ACTIVE" | "PENDING" | "BLOCKED";

export interface WorkspaceRunDisplayInfo {
  environmentChipText?: string;
  scopeChipText?: string;
  scopeLocked?: boolean;
  tenantChipText?: string;
  topBarTitle?: string;
  statusText?: WorkspaceRunStatus;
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
}

export interface WorkspaceRunStageRead {
  id: string;
  runId?: string;
  label: string;
  status: WorkspaceStageStatus;
  position?: number;
  startedAt?: string | null;
  completedAt?: string | null;
  taskLabel?: string | null;
}

export interface WorkspaceRunPlanStepRead {
  id: string;
  index: number;
  label: string;
  status: WorkspaceStageStatus;
}

export interface WorkspaceToolChoiceRead {
  id: string;
  name: string;
  reason: string;
  score: number;
  selected?: boolean;
}

export interface WorkspaceRunMetricRead {
  id: string;
  name: string;
  value: number;
  unit?: string | null;
  recordedAt?: string | null;
}

export interface WorkspaceRunEventRead {
  id: string;
  timestamp: string;
  actor?: "user" | "assistant" | "tool" | string | null;
  summary?: string | null;
  message?: string | null;
  eventType?: string | null;
}

export interface WorkspaceRunSummary {
  id: string;
  flowId?: string | null;
  sessionId?: string | null;
  title: string;
  status: WorkspaceRunStatus;
  tenantId?: string | null;
  environment?: string | null;
  scope?: string | null;
  parentRunId?: string | null;
  createdAt?: string | null;
  updatedAt?: string | null;
  display?: WorkspaceRunDisplayInfo | null;
  runDisplayId?: string;
  agentName?: string;
  agentPath?: string;
  tenant?: string;
  initiatedBy?: string;
}

export interface WorkspaceRunDetail extends WorkspaceRunSummary {
  traceId?: string | null;
  createdBy?: string | null;
  startedAt?: string | null;
  completedAt?: string | null;
  failedAt?: string | null;
  currentStep?: number;
  totalSteps?: number;
  plan?: WorkspaceRunPlanStepRead[];
  approval?: Record<string, unknown>;
  uncertainty?: Record<string, unknown>;
  evidence?: Record<string, unknown>;
  guardrails?: Record<string, unknown>;
  trace?: Record<string, unknown>;
  metadataJson?: Record<string, unknown>;
  stages?: WorkspaceRunStageRead[];
  toolChoices?: WorkspaceToolChoiceRead[];
  metrics?: WorkspaceRunMetricRead[];
  events?: WorkspaceRunEventRead[];
  guardrailChecks?: WorkspaceGuardrailCheckRead[];
  guardrailEvents?: WorkspaceGuardrailEventRead[];
  evidenceSources?: WorkspaceEvidenceSourceItem[];
  approvalRequests?: Array<Record<string, unknown>>;
  memoryEntries?: WorkspaceMemoryLedgerRow[];
  traceEvents?: WorkspaceTraceRawEvent[];
  memoryLedger?: WorkspaceMemoryLedgerRow[];
  opsEvalMetrics?: WorkspaceOpsEvalMetric[];
  latencySamples?: WorkspaceLatencySample[];
  stageSummary?: Record<string, number>;
  messageSummary?: Record<string, unknown> | null;
  traceSummary?: Record<string, unknown> | null;
}

export const useGetWorkspaceRunDetail: useQueryFunctionType<
  { runId?: string },
  WorkspaceRunDetail
> = (params, options?) => {
  const { query } = UseRequestProcessor();

  const getWorkspaceRunDetailFn = async (): Promise<WorkspaceRunDetail> => {
    const response = await api.get<WorkspaceRunDetail>(
      `${getURL("WORKSPACE")}/runs/${params.runId}`,
    );
    return response.data;
  };

  const queryResult: UseQueryResult<WorkspaceRunDetail, Error> = query(
    ["useGetWorkspaceRunDetail", params.runId],
    getWorkspaceRunDetailFn,
    {
      enabled: !!params.runId && (options?.enabled ?? true),
      refetchOnWindowFocus: false,
      retry: retryOnTransientNetworkError,
      retryDelay: transientNetworkRetryDelay,
      ...options,
    },
  );

  return queryResult;
};
