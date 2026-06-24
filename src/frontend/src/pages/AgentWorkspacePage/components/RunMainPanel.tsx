import {
  type PointerEvent as ReactPointerEvent,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import type { WorkspaceRunMessageRead } from "@/controllers/API/queries/workspace";
import { WorkspaceConversationThread } from "@/features/agent-workspace/components/WorkspaceConversationThread";
import {
  type WorkspacePromptComposer,
  WorkspacePromptInput,
} from "@/features/agent-workspace/components/WorkspacePromptInput";
import type { WorkspacePromptSubmitPayload } from "@/features/agent-workspace/contracts/workspaceUiTypes";
import type { ConversationMessage } from "@/features/conversation/contracts/conversationTypes";
import {
  COLLAPSED_TRACE_HEIGHT,
  DEFAULT_TRACE_HEIGHT,
  MAX_TRACE_HEIGHT,
  MAX_TRACE_HEIGHT_RATIO,
  MIN_TRACE_HEIGHT,
} from "../constants";
import { clampResizableValue } from "../hooks/useResizablePanel";
import type { WorkspaceTheme } from "../theme";
import type { AgentWorkspaceRun, TraceTab } from "../types";
import { ResizeHandle } from "./ResizeHandle";
import { RunHeader, type WorkspaceRunExportFormat } from "./RunHeader";
import { StepListCard } from "./StepListCard";
import { ToolChoiceCard } from "./ToolChoiceCard";
import { TraceConsoleBar } from "./TraceConsoleBar";

type RunMainPanelProps = {
  run?: AgentWorkspaceRun;
  flowId?: string | null;
  runId?: string;
  agentName?: string;
  availableAgents?: string[];
  theme: WorkspaceTheme;
  isLoadingRun?: boolean;
  messages?: (ConversationMessage | WorkspaceRunMessageRead)[];
  isLoadingMessages?: boolean;
  messagesError?: Error | null;
  onRetryMessages?: () => void;
  onCreateRun?: () => void;
  emptySessionTitle?: string;
  emptySessionAgentName?: string;
  onBranchRun?: () => void;
  onExportRun?: (
    format: WorkspaceRunExportFormat,
  ) => void | Promise<{ previewSummary?: string } | void>;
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
  onCreateRun,
  emptySessionTitle = "Default Session",
  emptySessionAgentName = "agent",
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

  const hasComposerAttachments =
    (promptComposer?.pendingFiles?.length ?? 0) > 0;
  const composerSlotClassName = hasComposerAttachments
    ? "h-[248px] shrink-0 sm:h-[232px]"
    : "h-[144px] shrink-0 sm:h-[128px]";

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
        <div className="flex min-h-0 min-w-0 flex-1 items-center justify-center px-6">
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
        <div
          className={composerSlotClassName}
          data-testid="workspace-composer-slot"
        >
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
        canExport={!!run.id}
        exportDisabledReason="Export is available after this session has a persisted workspace run."
      />
      <section className="flex min-h-0 flex-1 flex-col overflow-y-auto px-4 py-4">
        <WorkspaceConversationThread
          run={run}
          theme={theme}
          messages={(messages as WorkspaceRunMessageRead[]) ?? []}
          isLoadingMessages={isLoadingMessages}
          messagesError={messagesError}
          onRetryMessages={onRetryMessages}
          agentName={agentName}
          planningFallback={
            run.plan.length > 0 || run.toolChoices.length > 0 ? (
              <article className="flex items-start gap-3">
                <div
                  className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-[11px] font-semibold"
                  style={{
                    backgroundColor: theme.surfaceBlue,
                    border: `1px solid ${theme.surfaceBlueBorder}`,
                    color: theme.primaryStrong,
                  }}
                >
                  AI
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span
                      className="font-medium"
                      style={{ color: theme.textPrimary }}
                    >
                      {run.agentName}
                    </span>
                    <span
                      className="rounded-full px-2 py-0.5 text-[10px] uppercase tracking-[0.08em]"
                      style={{
                        backgroundColor: theme.pillBg,
                        border: `1px solid ${theme.pillBorder}`,
                        color: theme.textSecondary,
                      }}
                    >
                      Planning
                    </span>
                    <span style={{ color: theme.textTertiary }}>
                      {run.startedAt}
                    </span>
                  </div>
                  <p
                    className="mt-1 text-sm"
                    style={{ color: theme.textPrimary }}
                  >
                    I&apos;ll run this in {run.totalSteps} steps and share
                    evidence as I go.
                  </p>
                  <StepListCard plan={run.plan} theme={theme} />
                  <ToolChoiceCard toolChoices={run.toolChoices} theme={theme} />
                </div>
              </article>
            ) : undefined
          }
        />
      </section>
      <div
        className={composerSlotClassName}
        data-testid="workspace-composer-slot"
      >
        {run.status === "FAILED" || run.status === "COMPLETED" ? (
          <div className="mb-2 flex items-center justify-end gap-2 px-3">
            <button
              className="rounded px-3 py-1.5 text-[12px] disabled:cursor-not-allowed disabled:opacity-60"
              style={{
                border: `1px solid ${theme.panelBorder}`,
                backgroundColor: theme.surfaceMuted,
                color: theme.textPrimary,
              }}
              type="button"
              onClick={onCreateRun}
            >
              New run
            </button>
            <button
              className="rounded px-3 py-1.5 text-[12px] disabled:cursor-not-allowed disabled:opacity-60"
              disabled={!onBranchRun || isBranchingRun}
              style={{
                backgroundColor: theme.primary,
                color: theme.surface,
              }}
              type="button"
              onClick={onBranchRun}
            >
              Retry as new run
            </button>
          </div>
        ) : null}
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
        className="relative min-h-0 min-w-0 shrink-0"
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
