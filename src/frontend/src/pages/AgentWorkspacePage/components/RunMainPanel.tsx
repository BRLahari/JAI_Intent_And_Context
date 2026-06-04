import {
  type PointerEvent as ReactPointerEvent,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import type { WorkspaceRunMessageRead } from "@/controllers/API/queries/workspace/use-get-run-messages";
import {
  COLLAPSED_TRACE_HEIGHT,
  DEFAULT_TRACE_HEIGHT,
  MAX_TRACE_HEIGHT,
  MAX_TRACE_HEIGHT_RATIO,
  MIN_TRACE_HEIGHT,
} from "../constants";
import { clampResizableValue } from "../hooks/useResizablePanel";
import type { WorkspaceTheme } from "../theme";
import type { AgentWorkspaceRun, WorkspaceTab } from "../types";
import { ConversationThread } from "./ConversationThread";
import { ResizeHandle } from "./ResizeHandle";
import { RunHeader } from "./RunHeader";
import { TraceConsoleBar } from "./TraceConsoleBar";
import { WorkspacePromptInput } from "./WorkspacePromptInput";
import { WorkspaceTabs } from "./WorkspaceTabs";

type RunMainPanelProps = {
  run?: AgentWorkspaceRun;
  theme: WorkspaceTheme;
  isLoadingRun?: boolean;
  messages?: WorkspaceRunMessageRead[];
  isLoadingMessages?: boolean;
  messagesError?: Error | null;
  onRetryMessages?: () => void;
  emptySessionTitle?: string;
  emptySessionAgentName?: string;
  activeTab?: WorkspaceTab;
  onTabChange?: (tab: WorkspaceTab) => void;
  onBranchRun?: () => void;
  onExportRun?: () => void;
  onOpenRunMenu?: () => void;
  onSubmitPrompt?: (prompt: string) => boolean | Promise<boolean>;
  traceHeight?: number;
  onTraceHeightChange?: (height: number) => void;
};

const RUN_TAB_PLACEHOLDER_COPY: Record<
  Exclude<WorkspaceTab, "overview">,
  string
> = {
  guardrails: "Guardrails panel is ready for run safety checks.",
  evidence:
    "Evidence panel will show citations and supporting context when available.",
  trace: "Trace panel will show execution details when events are available.",
  memory:
    "Memory panel will show retained context when this run records memory.",
  ops: "Ops panel will show runtime and operational signals when available.",
};

type RunTabPlaceholderProps = {
  activeTab: Exclude<WorkspaceTab, "overview">;
  theme: WorkspaceTheme;
};

function RunTabPlaceholder({ activeTab, theme }: RunTabPlaceholderProps) {
  return (
    <section
      className="flex min-h-0 flex-1 items-center justify-center px-6 py-10"
      style={{ backgroundColor: theme.pageBg }}
    >
      <div
        className="max-w-[520px] rounded-2xl border px-6 py-5 text-center shadow-sm"
        style={{
          backgroundColor: theme.panelBg,
          borderColor: theme.panelBorder,
        }}
      >
        <p
          className="text-[11px] font-semibold uppercase tracking-[0.12em]"
          style={{ color: theme.textTertiary }}
        >
          {activeTab}
        </p>
        <p className="mt-2 text-sm" style={{ color: theme.textSecondary }}>
          {RUN_TAB_PLACEHOLDER_COPY[activeTab]}
        </p>
      </div>
    </section>
  );
}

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
  theme,
  isLoadingRun = false,
  messages,
  isLoadingMessages = false,
  messagesError = null,
  onRetryMessages,
  emptySessionTitle = "Default Session",
  emptySessionAgentName = "agent",
  activeTab = "overview",
  onTabChange,
  onBranchRun,
  onExportRun,
  onOpenRunMenu,
  onSubmitPrompt,
  traceHeight = DEFAULT_TRACE_HEIGHT,
  onTraceHeightChange,
}: RunMainPanelProps) {
  const [traceCollapsed, setTraceCollapsed] = useState(false);
  const dragCleanupRef = useRef<(() => void) | null>(null);

  useEffect(
    () => () => {
      dragCleanupRef.current?.();
    },
    [],
  );

  const startTraceResize = useCallback(
    (event: ReactPointerEvent<HTMLDivElement>) => {
      if (traceCollapsed) {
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
    [onTraceHeightChange, traceCollapsed, traceHeight],
  );

  const consoleHeight = traceCollapsed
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
            agentName={emptySessionAgentName}
            run={run}
            theme={theme}
            onSubmitPrompt={onSubmitPrompt}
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
      />
      {/* API/data orchestration stays in AgentWorkspacePage or containers so main and inspector tabs share page state. */}
      <WorkspaceTabs
        theme={theme}
        activeTab={activeTab}
        onTabChange={onTabChange}
      />
      {activeTab === "overview" ? (
        <ConversationThread
          run={run}
          theme={theme}
          messages={messages ?? []}
          isLoadingMessages={isLoadingMessages}
          messagesError={messagesError}
          onRetryMessages={onRetryMessages}
        />
      ) : (
        <RunTabPlaceholder activeTab={activeTab} theme={theme} />
      )}
      <div className="h-[128px] shrink-0">
        <WorkspacePromptInput
          run={run}
          theme={theme}
          onSubmitPrompt={onSubmitPrompt}
        />
      </div>
      <div
        className="relative shrink-0 min-h-0"
        style={{ height: consoleHeight }}
      >
        {!traceCollapsed ? (
          <ResizeHandle
            ariaLabel="Resize trace console"
            className="absolute left-0 top-0 z-10"
            onResizeStart={startTraceResize}
            orientation="horizontal"
            theme={theme}
          />
        ) : null}
        <TraceConsoleBar
          run={run}
          theme={theme}
          collapsed={traceCollapsed}
          onToggleCollapsed={setTraceCollapsed}
        />
      </div>
    </main>
  );
}
