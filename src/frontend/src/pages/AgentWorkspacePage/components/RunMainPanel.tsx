import {
  type PointerEvent as ReactPointerEvent,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import type { WorkspaceRunMessageRead } from "@/controllers/API/queries/workspace";
import {
  COLLAPSED_TRACE_HEIGHT,
  DEFAULT_TRACE_HEIGHT,
  MAX_TRACE_HEIGHT,
  MAX_TRACE_HEIGHT_RATIO,
  MIN_TRACE_HEIGHT,
} from "../constants";
import { clampResizableValue } from "../hooks/useResizablePanel";
import type { WorkspaceTheme } from "../theme";
import type { AgentWorkspaceRun, TraceTab, WorkspaceTab } from "../types";
import { ConversationThread } from "./ConversationThread";
import {
  MainEvidencePanel,
  type MainEvidencePanelData,
  MainGuardrailsPanel,
  type MainGuardrailsPanelData,
  MainMemoryPanel,
  type MainMemoryPanelData,
  MainOpsPanel,
  type MainOpsPanelData,
  MainTracePanel,
  type MainTracePanelData,
} from "./main-panels";
import { ResizeHandle } from "./ResizeHandle";
import { RunHeader } from "./RunHeader";
import { TraceConsoleBar } from "./TraceConsoleBar";
import {
  type WorkspacePromptComposer,
  WorkspacePromptInput,
  type WorkspacePromptSubmitPayload,
} from "./WorkspacePromptInput";
import { WorkspaceTabs } from "./WorkspaceTabs";

type RunMainPanelProps = {
  run?: AgentWorkspaceRun;
  flowId?: string | null;
  runId?: string;
  agentName?: string;
  availableAgents?: string[];
  theme: WorkspaceTheme;
  isLoadingRun?: boolean;
  messages?: WorkspaceRunMessageRead[];
  isLoadingMessages?: boolean;
  messagesError?: Error | null;
  onRetryMessages?: () => void;
  guardrailsData?: MainGuardrailsPanelData;
  isLoadingGuardrails?: boolean;
  guardrailsError?: Error | null;
  onRetryGuardrails?: () => void;
  evidenceData?: MainEvidencePanelData;
  isLoadingEvidence?: boolean;
  evidenceError?: Error | null;
  onRetryEvidence?: () => void;
  traceData?: MainTracePanelData;
  isLoadingTrace?: boolean;
  traceError?: Error | null;
  onRetryTrace?: () => void;
  memoryData?: MainMemoryPanelData;
  isLoadingMemory?: boolean;
  memoryError?: Error | null;
  onRetryMemory?: () => void;
  opsData?: MainOpsPanelData;
  isLoadingOps?: boolean;
  opsError?: Error | null;
  onRetryOps?: () => void;
  emptySessionTitle?: string;
  emptySessionAgentName?: string;
  activeTab?: WorkspaceTab;
  onTabChange?: (tab: WorkspaceTab) => void;
  onBranchRun?: () => void;
  onExportRun?: () => void;
  onOpenRunMenu?: () => void;
  isBranchingRun?: boolean;
  isExportingRun?: boolean;
  isUpdatingRun?: boolean;
  actionsDisabled?: boolean;
  isSubmittingPrompt?: boolean;
  isPromptCancellable?: boolean;
  isStopLoading?: boolean;
  onStopPrompt?: () => void | Promise<void>;
  onSubmitPrompt?: (
    payload: WorkspacePromptSubmitPayload,
  ) => boolean | Promise<boolean>;
  onAttachmentUploadInFlightChange?: (isUploadInFlight: boolean) => void;
  promptComposer?: WorkspacePromptComposer;
  traceConsoleRun?: AgentWorkspaceRun;
  traceConsoleTab?: TraceTab;
  onTraceConsoleTabChange?: (tab: TraceTab) => void;
  bottomRawEventsLoading?: boolean;
  bottomRawEventsError?: Error | string | null;
  onRetryBottomRawEvents?: () => void;
  bottomGuardrailsLoading?: boolean;
  bottomGuardrailsError?: Error | string | null;
  onRetryBottomGuardrails?: () => void;
  traceCollapsed?: boolean;
  onTraceCollapsedChange?: (collapsed: boolean) => void;
  traceHeight?: number;
  onTraceHeightChange?: (height: number) => void;
};

const getMaxTraceHeight = () => {
  if (typeof window === "undefined") {
    return MAX_TRACE_HEIGHT;
  }

  return Math.min(
    MAX_TRACE_HEIGHT,
    window.innerHeight * MAX_TRACE_HEIGHT_RATIO,
  );
};

export function RunMainPanel({
  run,
  flowId,
  runId,
  agentName,
  availableAgents,
  theme,
  isLoadingRun = false,
  messages,
  isLoadingMessages = false,
  messagesError = null,
  onRetryMessages,
  guardrailsData,
  isLoadingGuardrails = false,
  guardrailsError = null,
  onRetryGuardrails,
  evidenceData,
  isLoadingEvidence = false,
  evidenceError = null,
  onRetryEvidence,
  traceData,
  isLoadingTrace = false,
  traceError = null,
  onRetryTrace,
  memoryData,
  isLoadingMemory = false,
  memoryError = null,
  onRetryMemory,
  opsData,
  isLoadingOps = false,
  opsError = null,
  onRetryOps,
  emptySessionTitle = "Default Session",
  emptySessionAgentName = "agent",
  activeTab = "overview",
  onTabChange,
  onBranchRun,
  onExportRun,
  onOpenRunMenu,
  isBranchingRun = false,
  isExportingRun = false,
  isUpdatingRun = false,
  actionsDisabled = false,
  isSubmittingPrompt = false,
  isPromptCancellable = false,
  isStopLoading = false,
  onStopPrompt,
  onSubmitPrompt,
  onAttachmentUploadInFlightChange,
  promptComposer,
  traceConsoleRun,
  traceConsoleTab,
  onTraceConsoleTabChange,
  bottomRawEventsLoading = false,
  bottomRawEventsError = null,
  onRetryBottomRawEvents,
  bottomGuardrailsLoading = false,
  bottomGuardrailsError = null,
  onRetryBottomGuardrails,
  traceCollapsed,
  onTraceCollapsedChange,
  traceHeight = DEFAULT_TRACE_HEIGHT,
  onTraceHeightChange,
}: RunMainPanelProps) {
  const [internalTraceCollapsed, setInternalTraceCollapsed] = useState(false);
  const dragCleanupRef = useRef<(() => void) | null>(null);

  useEffect(
    () => () => {
      dragCleanupRef.current?.();
    },
    [],
  );

  const resolvedTraceCollapsed = traceCollapsed ?? internalTraceCollapsed;

  const handleTraceCollapsedChange = useCallback(
    (collapsed: boolean) => {
      if (traceCollapsed === undefined) {
        setInternalTraceCollapsed(collapsed);
      }
      onTraceCollapsedChange?.(collapsed);
    },
    [traceCollapsed, onTraceCollapsedChange],
  );

  const startTraceResize = useCallback(
    (event: ReactPointerEvent<HTMLDivElement>) => {
      if (resolvedTraceCollapsed) {
        return;
      }

      dragCleanupRef.current?.();
      event.preventDefault();

      const startY = event.clientY;
      const startHeight = clampResizableValue(
        traceHeight,
        MIN_TRACE_HEIGHT,
        getMaxTraceHeight(),
      );
      const previousCursor = document.body.style.cursor;
      const previousUserSelect = document.body.style.userSelect;

      document.body.style.cursor = "row-resize";
      document.body.style.userSelect = "none";

      const handlePointerMove = (moveEvent: PointerEvent) => {
        const maxTraceHeight = getMaxTraceHeight();
        const nextHeight = clampResizableValue(
          startHeight - (moveEvent.clientY - startY),
          MIN_TRACE_HEIGHT,
          maxTraceHeight,
        );
        onTraceHeightChange?.(nextHeight);
      };

      const stopResize = () => {
        document.removeEventListener("pointermove", handlePointerMove);
        document.removeEventListener("pointerup", stopResize);
        document.removeEventListener("pointercancel", stopResize);
        document.body.style.cursor = previousCursor;
        document.body.style.userSelect = previousUserSelect;
        dragCleanupRef.current = null;
      };

      document.addEventListener("pointermove", handlePointerMove);
      document.addEventListener("pointerup", stopResize);
      document.addEventListener("pointercancel", stopResize);
      dragCleanupRef.current = stopResize;
    },
    [onTraceHeightChange, resolvedTraceCollapsed, traceHeight],
  );

  const consoleHeight = resolvedTraceCollapsed
    ? COLLAPSED_TRACE_HEIGHT
    : clampResizableValue(traceHeight, MIN_TRACE_HEIGHT, getMaxTraceHeight());

  if (!run) {
    return (
      <main
        className="flex min-h-0 min-w-0 flex-1 flex-col"
        data-testid={
          isLoadingRun ? "workspace-run-loading" : "empty-workspace-session"
        }
        style={{ backgroundColor: theme.pageBg }}
      >
        <div className="flex min-h-0 flex-1 items-center justify-center px-6">
          <div className="max-w-[520px] text-center">
            <p
              className="text-[11px] font-semibold uppercase tracking-[0.12em]"
              style={{ color: theme.textTertiary }}
            >
              {isLoadingRun ? "Workspace run" : "Local session"}
            </p>
            <h2
              className="mt-2 text-2xl font-semibold"
              style={{ color: theme.textPrimary }}
            >
              {isLoadingRun ? "Loading run..." : emptySessionTitle}
            </h2>
            <p className="mt-3 text-sm" style={{ color: theme.textSecondary }}>
              {isLoadingRun
                ? "Loading the selected workspace run detail."
                : "Start with a prompt. This workspace session is local until the first execution binds it to a workspace run."}
            </p>
          </div>
        </div>
        <div className="h-[128px] shrink-0">
          <WorkspacePromptInput
            agentName={agentName ?? emptySessionAgentName}
            availableAgents={availableAgents}
            flowId={flowId}
            run={run}
            runId={runId}
            theme={theme}
            isLoading={isLoadingRun}
            isSubmittingPrompt={isSubmittingPrompt}
            isPromptCancellable={isPromptCancellable}
            isStopLoading={isStopLoading}
            allowInitialRunCreation
            onSubmitPrompt={onSubmitPrompt}
            onStopPrompt={onStopPrompt}
            onAttachmentUploadInFlightChange={onAttachmentUploadInFlightChange}
            composer={promptComposer}
          />
        </div>
      </main>
    );
  }

  const renderActiveTab = () => {
    switch (activeTab) {
      case "overview":
        return (
          <ConversationThread
            run={run}
            theme={theme}
            messages={messages ?? []}
            isLoadingMessages={isLoadingMessages}
            messagesError={messagesError}
            onRetryMessages={onRetryMessages}
          />
        );
      case "guardrails":
        return (
          <MainGuardrailsPanel
            run={run}
            theme={theme}
            data={guardrailsData}
            isLoading={isLoadingGuardrails}
            error={guardrailsError}
            onRetry={onRetryGuardrails}
          />
        );
      case "evidence":
        return (
          <MainEvidencePanel
            run={run}
            theme={theme}
            data={evidenceData}
            isLoading={isLoadingEvidence}
            error={evidenceError}
            onRetry={onRetryEvidence}
          />
        );
      case "trace":
        return (
          <MainTracePanel
            run={run}
            theme={theme}
            data={traceData}
            isLoading={isLoadingTrace}
            error={traceError}
            onRetry={onRetryTrace}
          />
        );
      case "memory":
        return (
          <MainMemoryPanel
            run={run}
            theme={theme}
            data={memoryData}
            isLoading={isLoadingMemory}
            error={memoryError}
            onRetry={onRetryMemory}
          />
        );
      case "ops":
        return (
          <MainOpsPanel
            run={run}
            theme={theme}
            data={opsData}
            isLoading={isLoadingOps}
            error={opsError}
            onRetry={onRetryOps}
          />
        );
    }
  };

  return (
    <main
      className="flex min-h-0 min-w-0 flex-1 flex-col"
      data-testid="workspace-run-detail"
      style={{ backgroundColor: theme.pageBg }}
    >
      <RunHeader
        run={run}
        theme={theme}
        onBranchRun={onBranchRun}
        onExportRun={onExportRun}
        onOpenRunMenu={onOpenRunMenu}
        isBranchingRun={isBranchingRun}
        isExportingRun={isExportingRun}
        isUpdatingRun={isUpdatingRun}
        actionsDisabled={actionsDisabled}
      />
      {/* API/data orchestration stays in AgentWorkspacePage or containers so main and inspector tabs share page state. */}
      <WorkspaceTabs
        theme={theme}
        activeTab={activeTab}
        onTabChange={onTabChange}
      />
      {renderActiveTab()}
      <div className="h-[128px] shrink-0">
        <WorkspacePromptInput
          agentName={agentName}
          availableAgents={availableAgents}
          flowId={flowId}
          run={run}
          runId={runId}
          theme={theme}
          isLoading={isLoadingRun}
          isSubmittingPrompt={isSubmittingPrompt}
          isPromptCancellable={isPromptCancellable}
          isStopLoading={isStopLoading}
          onSubmitPrompt={onSubmitPrompt}
          onStopPrompt={onStopPrompt}
          onAttachmentUploadInFlightChange={onAttachmentUploadInFlightChange}
          composer={promptComposer}
        />
      </div>
      <div
        className="relative shrink-0 min-h-0"
        style={{ height: consoleHeight }}
      >
        {!resolvedTraceCollapsed ? (
          <ResizeHandle
            ariaLabel="Resize trace console"
            className="absolute left-0 top-0 z-10"
            onResizeStart={startTraceResize}
            orientation="horizontal"
            theme={theme}
          />
        ) : null}
        <TraceConsoleBar
          run={traceConsoleRun ?? run}
          theme={theme}
          activeTab={traceConsoleTab}
          onTraceTabChange={onTraceConsoleTabChange}
          rawEventsLoading={bottomRawEventsLoading}
          rawEventsError={bottomRawEventsError}
          onRetryRawEvents={onRetryBottomRawEvents}
          guardrailsLoading={bottomGuardrailsLoading}
          guardrailsError={bottomGuardrailsError}
          onRetryGuardrails={onRetryBottomGuardrails}
          collapsed={resolvedTraceCollapsed}
          onToggleCollapsed={handleTraceCollapsedChange}
        />
      </div>
    </main>
  );
}
